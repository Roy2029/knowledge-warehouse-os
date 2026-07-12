"""Study Session 服务 —— 阅读地图生成、问答、总结。"""

import json
import logging
from datetime import datetime, timezone

import numpy as np
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from research_os.models.chunk import Chunk
from research_os.models.document import Document
from research_os.models.knowledge_note import KnowledgeNote, NoteStatus
from research_os.models.source import Source
from research_os.models.study_session import StudySession, SessionStatus
from research_os.models.topic import Topic
from research_os.services.embedding import blob_to_embedding, embed_texts
from research_os.services.llm import get_llm_provider, LLMServiceError

logger = logging.getLogger(__name__)

# ---- Pydantic schemas for LLM structured output ----

# DeepSeek 不支持 OpenAI 原生的 json_schema 模式（response_format: json_schema），
# 仅支持 json_object 模式。因此 output_schema 只用于：(1) 注入 prompt 示例，
# (2) 返回后校验。这意味着 prompt 中必须提供清晰的字段说明和示例。


class ReadingOrderItem(BaseModel):
    """阅读顺序中的一项。"""
    title: str = Field(description="资料标题")
    reason: str = Field(description="推荐先读/后读此资料的理由")
    priority: int = Field(description="阅读优先级，1 为最优先", ge=1)
    document_id: str = Field(default="", description="对应的 Document ID（如已知）")


class CoreConcept(BaseModel):
    """一个核心概念。"""
    name: str = Field(description="概念名称，3-8 个字")
    description: str = Field(description="概念的一句话描述，20-80 字")
    related_documents: list[str] = Field(
        default_factory=list,
        description="与此概念相关的资料标题列表",
    )


class ReadingMapOutput(BaseModel):
    """阅读地图结构化输出。"""
    reading_order: list[ReadingOrderItem] = Field(
        default_factory=list,
        description="推荐阅读顺序，按优先级从高到低排列，应覆盖所有资料",
    )
    core_concepts: list[CoreConcept] = Field(
        default_factory=list,
        description="这批资料涉及的核心概念，3-8 个为宜",
    )
    estimated_reading_time: str = Field(
        default="",
        description="预估总阅读时间，如'约 3 小时'",
    )
    suggested_approach: str = Field(
        default="",
        description="学习建议，50-200 字",
    )

    @model_validator(mode="after")
    def check_not_empty(self) -> "ReadingMapOutput":
        """验证阅读地图至少有阅读顺序或核心概念。"""
        if not self.reading_order and not self.core_concepts:
            raise ValueError("reading_order 和 core_concepts 不能同时为空")
        return self


class EvidenceRef(BaseModel):
    """问答证据引用。"""
    document_id: str = Field(default="", description="引用来源的 Document ID")
    chunk_id: str = Field(default="", description="引用来源的 Chunk ID")
    quote: str = Field(default="", description="原文引用，不超过 100 字")
    relevance: str = Field(default="indirect", description="相关性: direct 或 indirect")


class AskOutput(BaseModel):
    """问答结构化输出。"""
    answer: str = Field(description="基于资料的回答，100-500 字。如资料无相关信息则明确说明")
    evidence_refs: list[EvidenceRef] = Field(
        default_factory=list,
        description="支持回答的证据引用列表",
    )
    confidence: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="置信度，0.0-1.0",
    )

    @model_validator(mode="after")
    def check_not_empty(self) -> "AskOutput":
        """验证 answer 不能为空（除非资料中确实无信息）。"""
        if not self.answer and not self.evidence_refs:
            raise ValueError("answer 和 evidence_refs 不能同时为空")
        return self


# ---- Service functions ----


async def get_session_document_ids(
    db: AsyncSession, session: StudySession
) -> list[str]:
    """获取 Study Session 的资料范围内所有 Document ID。"""
    doc_ids: set[str] = set()

    # 通过 Topic 关联（需要 eager load）
    stmt = (
        select(StudySession)
        .options(
            selectinload(StudySession.topics).selectinload(Topic.documents),
            selectinload(StudySession.documents),
        )
        .where(StudySession.id == session.id)
    )
    result = await db.execute(stmt)
    session_full = result.scalar_one()

    for topic in session_full.topics:
        for doc in topic.documents:
            doc_ids.add(doc.id)

    for doc in session_full.documents:
        doc_ids.add(doc.id)

    return list(doc_ids)


async def get_session_document_texts(
    db: AsyncSession, session: StudySession, max_chars: int = 2000
) -> list[dict]:
    """获取 Session 范围内所有 Document 的标题和前 N 字内容。"""
    doc_ids = await get_session_document_ids(db, session)

    if not doc_ids:
        return []

    stmt = select(Document).where(Document.id.in_(doc_ids))
    result = await db.execute(stmt)
    docs = result.scalars().all()

    return [
        {
            "document_id": doc.id,
            "title": doc.title or "未命名文档",
            "content": (doc.content or "")[:max_chars],
        }
        for doc in docs
    ]


async def _search_in_documents(
    db: AsyncSession,
    query: str,
    document_ids: list[str],
    top_k: int = 5,
    strategy: str = "hybrid",
) -> list[dict]:
    """在指定 Document 范围内搜索相关 Chunk。

    支持三种检索策略：
    - "vector": 纯向量语义检索
    - "bm25": 纯 BM25 关键词检索
    - "hybrid" (默认): 向量 + BM25，通过 RRF 融合排序
    """
    if not document_ids:
        return []

    # 加载范围内所有带 embedding 的 chunk
    stmt = (
        select(Chunk)
        .join(Document, Chunk.document_id == Document.id)
        .options(joinedload(Chunk.document).joinedload(Document.source))
        .where(
            Chunk.document_id.in_(document_ids),
            Chunk.embedding.isnot(None),
        )
    )
    result = await db.execute(stmt)
    chunks = list(result.unique().scalars().all())

    if not chunks:
        return []

    # chunk_id → chunk 映射
    chunk_map: dict[str, Chunk] = {c.id: c for c in chunks}
    chunk_id_list = [c.id for c in chunks]

    final_scores: dict[str, float] = {}
    vector_match_ids: set[str] = set()
    bm25_match_ids: set[str] = set()
    vector_results: list[tuple[str, float]] = []
    bm25_results: list[tuple[str, float]] = []

    # ---- 向量检索 ----
    if strategy in ("vector", "hybrid"):
        query_embeddings = await embed_texts([query])
        query_vec = np.array(query_embeddings[0], dtype=np.float32)

        chunk_vecs = np.array(
            [blob_to_embedding(c.embedding) for c in chunks], dtype=np.float32
        )
        query_norm = np.linalg.norm(query_vec)
        chunk_norms = np.linalg.norm(chunk_vecs, axis=1)
        denom = query_norm * chunk_norms
        denom = np.where(denom == 0, 1e-8, denom)
        sim_scores = np.dot(chunk_vecs, query_vec) / denom

        top_n = min(20, len(chunks))
        top_indices = np.argsort(sim_scores)[::-1][:top_n]
        vector_results = [
            (chunk_id_list[i], float(sim_scores[i]))
            for i in top_indices if sim_scores[i] > 0
        ]
        vector_match_ids = {cid for cid, _ in vector_results}

        if strategy == "vector":
            final_scores = {cid: score for cid, score in vector_results}

    # ---- BM25 关键词检索 ----
    if strategy in ("bm25", "hybrid"):
        from research_os.services.bm25 import build_bm25_index, bm25_search

        all_chunk_pairs = [(c.id, c.content or "") for c in chunks]
        bm25_index = build_bm25_index(all_chunk_pairs)
        if bm25_index is not None:
            bm25_results = bm25_search(query, bm25_index, chunk_id_list, top_k=20)
            bm25_match_ids = {cid for cid, _ in bm25_results}

            if strategy == "bm25":
                final_scores = {cid: score for cid, score in bm25_results}

    # ---- RRF 融合 ----
    if strategy == "hybrid":
        from research_os.services.bm25 import RRF_K

        final_scores = {}
        for rank, (cid, _) in enumerate(vector_results, start=1):
            final_scores[cid] = 1.0 / (RRF_K + rank)
        for rank, (cid, _) in enumerate(bm25_results, start=1):
            final_scores[cid] = final_scores.get(cid, 0) + 1.0 / (RRF_K + rank)

    # 按最终分数排序取 top_k
    sorted_ids = sorted(final_scores.keys(), key=lambda cid: final_scores[cid], reverse=True)[:top_k]

    # 构建结果
    results = []
    for cid in sorted_ids:
        chunk = chunk_map[cid]
        score = round(final_scores.get(cid, 0), 4)
        doc = chunk.document
        src = doc.source if doc else None
        # 标注匹配来源
        if cid in vector_match_ids and cid in bm25_match_ids:
            match_type = "bm25+vec"
        elif cid in vector_match_ids:
            match_type = "vector"
        elif cid in bm25_match_ids:
            match_type = "bm25"
        else:
            match_type = strategy
        results.append({
            "chunk_id": cid,
            "document_id": chunk.document_id,
            "source_title": src.title if src else None,
            "document_title": doc.title if doc else None,
            "content": chunk.content,
            "score": score,
            "match_type": match_type,
        })

    return results


async def generate_reading_map(
    db: AsyncSession, session: StudySession
) -> dict:
    """生成阅读地图。"""
    provider = get_llm_provider()
    doc_texts = await get_session_document_texts(db, session)

    if not doc_texts:
        raise ValueError("请先添加研究资料")

    # 如果文档超过 50 个，按 Topic 分组生成概览
    if len(doc_texts) > 50:
        return await _generate_reading_map_overview(db, session, doc_texts)

    # 组装文档列表
    docs_json = []
    for i, doc in enumerate(doc_texts):
        docs_json.append({
            "index": i + 1,
            "document_id": doc["document_id"],
            "title": doc["title"],
            "preview": doc["content"][:500],
        })

    # 构建输出示例（使用与 ReadingMapOutput 一致的字段名）
    output_example = json.dumps({
        "reading_order": [
            {
                "title": "资料标题",
                "reason": "此资料建立了 RAG 的基础概念，应先阅读以理解后续内容",
                "priority": 1,
                "document_id": doc_texts[0]["document_id"][:12] if doc_texts else "doc_xxx",
            },
        ],
        "core_concepts": [
            {
                "name": "RAG",
                "description": "检索增强生成，将信息检索与文本生成结合的 AI 架构",
                "related_documents": ["资料 A", "资料 B"],
            },
        ],
        "estimated_reading_time": "约 3 小时",
        "suggested_approach": "建议先建立 RAG 基础认知，再深入到 Agent 记忆与工作流，最后阅读企业落地案例",
    }, ensure_ascii=False, indent=2)

    system_prompt = (
        "你是一个专业的研究助手。你的任务是根据提供的资料列表，为用户生成一份阅读地图。\n"
        "阅读地图应该帮助用户按照合理的顺序阅读这些资料，并提取核心概念。\n"
        "请严格按要求的 JSON 格式返回结果，不要添加额外说明。"
    )
    prompt = (
        f"以下是 {len(doc_texts)} 份研究资料的列表：\n\n"
        f"{_format_docs(docs_json)}\n\n"
        f"请生成阅读地图，包括：\n"
        f"1. reading_order: 推荐的阅读顺序（按优先级从高到低排列所有资料，每项包含 title/reason/priority/document_id）\n"
        f"2. core_concepts: 这批资料涉及的核心概念（3-8 个），每个包含 name/description/related_documents\n"
        f"3. estimated_reading_time: 预估阅读时间\n"
        f"4. suggested_approach: 学习建议\n\n"
        f"输出示例（请参考此格式，但用实际内容填充）：\n"
        f"```json\n{output_example}\n```"
    )

    # ---- 首次尝试：JSON 模式 ----
    try:
        output = await provider.chat(
            prompt=prompt,
            system_prompt=system_prompt,
            output_schema=ReadingMapOutput,
        )
        result = output.model_dump() if hasattr(output, "model_dump") else output
    except (LLMServiceError, ValueError) as first_error:
        # JSON 模式失败（空结果触发 model_validator → ValueError → LLMServiceError，
        # 或 JSON 解析失败 → LLMServiceError）
        logger.warning(
            "First attempt (JSON mode) failed for reading map (%d docs): %s. Retrying...",
            len(doc_texts), first_error,
        )
        result = {"reading_order": [], "core_concepts": [], "estimated_reading_time": "", "suggested_approach": ""}

    # ---- 空结果 fallback：非 JSON 模式重试 ----
    if not result.get("reading_order") and not result.get("core_concepts"):
        logger.warning(
            "Reading map is empty with %d documents, retrying with simpler prompt",
            len(doc_texts),
        )
        simple_prompt = (
            f"以下是 {len(doc_texts)} 份研究资料，请为其生成阅读地图。\n\n"
            f"{_format_docs(docs_json)}\n\n"
            f"请用中文输出，直接以 JSON 格式返回（无需 markdown 包裹）：\n\n"
            f"输出示例：\n```json\n{output_example}\n```"
        )
        try:
            retry_output = await provider.chat(
                prompt=simple_prompt,
                system_prompt="你是一个专业的研究助手。请根据资料列表生成阅读地图，帮助用户规划阅读顺序。",
                temperature=0.3,
            )
            retry_text = retry_output if isinstance(retry_output, str) else str(retry_output)
            parsed = _try_parse_json_to_reading_map(retry_text, doc_texts)
            if parsed is not None:
                result = parsed
                logger.info("Retry succeeded: parsed reading map with %d items in reading_order, %d concepts",
                            len(result.get("reading_order", [])), len(result.get("core_concepts", [])))
            else:
                logger.warning("Retry response could not be parsed as structured JSON, using raw text")
                result["suggested_approach"] = retry_text[:2000]
                result["estimated_reading_time"] = "无法预估"
        except Exception as retry_exc:
            logger.warning("Retry with simple prompt also failed: %s", retry_exc)
            result["suggested_approach"] = f"阅读地图生成失败，请稍后重试。错误: {retry_exc}"

    # 添加生成时间
    result["generated_at"] = datetime.now(timezone.utc).isoformat()

    # 存储到 session
    session.reading_map = result
    await db.commit()

    return result


async def _generate_reading_map_overview(
    db: AsyncSession,
    session: StudySession,
    doc_texts: list[dict],
) -> dict:
    """当文档 > 50 时，按 Topic 生成概览级别的地图。"""
    provider = get_llm_provider()

    # 按 Topic 分组
    stmt = (
        select(StudySession)
        .options(selectinload(StudySession.topics).selectinload(Topic.documents))
        .where(StudySession.id == session.id)
    )
    result = await db.execute(stmt)
    session_full = result.scalar_one()

    topic_groups = []
    for topic in session_full.topics:
        topic_groups.append({
            "topic_name": topic.name,
            "document_count": len(topic.documents),
            "document_titles": [d.title or "未命名" for d in topic.documents[:5]],
        })

    # 概览模式输出示例
    overview_example = json.dumps({
        "reading_order": [
            {"title": "主题 A 相关文档", "reason": "先建立基础认知", "priority": 1, "document_id": ""},
            {"title": "主题 B 进阶内容", "reason": "在上一个主题基础上深入", "priority": 2, "document_id": ""},
        ],
        "core_concepts": [
            {"name": "概念名", "description": "该概念的一句话描述", "related_documents": ["资料 1", "资料 2"]},
        ],
        "estimated_reading_time": "约 10 小时",
        "suggested_approach": "按主题分组阅读，每个主题先概览再精读",
    }, ensure_ascii=False, indent=2)

    system_prompt = (
        "你是一个专业的研究助手。资料数量较多，请按主题分组生成概览级别的阅读地图。"
        "请严格按要求的 JSON 格式返回结果。"
    )
    prompt = (
        f"研究项目包含 {len(doc_texts)} 份资料，分为 {len(topic_groups)} 个主题：\n\n"
        f"{_format_docs(topic_groups)}\n\n"
        f"请为这些主题生成概览级别的阅读地图。\n\n"
        f"输出示例：\n```json\n{overview_example}\n```"
    )

    # 首次尝试（JSON 模式）
    try:
        output = await provider.chat(
            prompt=prompt,
            system_prompt=system_prompt,
            output_schema=ReadingMapOutput,
        )
        result = output.model_dump() if hasattr(output, "model_dump") else output
    except (LLMServiceError, ValueError) as first_error:
        logger.warning("Overview first attempt failed: %s. Retrying...", first_error)
        result = {"reading_order": [], "core_concepts": [], "estimated_reading_time": "", "suggested_approach": ""}

    # 空结果 fallback
    if not result.get("reading_order") and not result.get("core_concepts"):
        logger.warning(
            "LLM returned empty overview reading map for %d topics, retrying",
            len(topic_groups),
        )
        simple_prompt = (
            f"研究项目包含 {len(doc_texts)} 份资料，分为 {len(topic_groups)} 个主题：\n\n"
            f"{_format_docs(topic_groups)}\n\n"
            f"请为这些主题生成概览级别的阅读地图，直接以 JSON 格式返回：\n\n"
            f"输出示例：\n```json\n{overview_example}\n```"
        )
        try:
            retry_output = await provider.chat(
                prompt=simple_prompt,
                system_prompt="你是一个专业的研究助手。请按主题分组生成阅读地图。",
                temperature=0.3,
            )
            retry_text = retry_output if isinstance(retry_output, str) else str(retry_output)
            parsed = _try_parse_json_to_reading_map(retry_text, doc_texts)
            if parsed is not None:
                result = parsed
            else:
                result["suggested_approach"] = retry_text[:2000]
        except Exception as retry_exc:
            logger.warning("Overview retry also failed: %s", retry_exc)

    result["generated_at"] = datetime.now(timezone.utc).isoformat()
    result["_overview_mode"] = True

    session.reading_map = result
    await db.commit()
    return result


async def ask_question(
    db: AsyncSession,
    session: StudySession,
    question: str,
) -> dict:
    """在 Session 资料范围内问答。"""
    provider = get_llm_provider()
    doc_ids = await get_session_document_ids(db, session)

    if not doc_ids:
        raise ValueError("请先添加研究资料")

    # 检索相关 chunk
    search_results = await _search_in_documents(db, question, doc_ids, top_k=5)

    # 组装上下文
    context_parts = []
    for i, sr in enumerate(search_results):
        context_parts.append(
            f"[{i + 1}] 来源: {sr['document_title'] or '未命名'} | "
            f"({sr['source_title'] or '未知来源'})\n{sr['content']}"
        )
    context = "\n\n".join(context_parts) if context_parts else "未找到相关资料"

    system_prompt = (
        "你是一个严谨的研究助手。请基于提供的资料上下文回答用户的问题。\n"
        "规则：\n"
        "1. 只基于提供的资料回答，不要使用外部知识。\n"
        "2. 如果资料中没有相关信息，明确说明'资料中未找到相关信息'。\n"
        "3. 每个关键论断必须标注引用来源编号（如 [1]、[2]）。\n"
        "4. 请严格按要求的 JSON 格式返回结果。\n"
        "\n"
        "evidence_refs 格式：每个引用包含 document_id, chunk_id (如果有), "
        "quote (引用原文), relevance (direct/indirect)。"
    )
    prompt = (
        f"## 资料上下文\n\n{context}\n\n"
        f"## 用户问题\n\n{question}"
    )

    # 首次尝试（JSON 模式）
    try:
        output = await provider.chat(
            prompt=prompt,
            system_prompt=system_prompt,
            output_schema=AskOutput,
        )
        result = output.model_dump() if hasattr(output, "model_dump") else output
    except (LLMServiceError, ValueError) as first_error:
        # JSON 模式失败 → 初始化空结果，触发 fallback
        logger.warning("First attempt (JSON mode) failed for Q&A: %s", first_error)
        result = {"answer": "", "evidence_refs": [], "confidence": 0.0}

    # 如果 LLM 返回了空 JSON，用更简单的 prompt 重试一次
    if not result.get("answer") and search_results:
        logger.warning("LLM returned empty answer despite having search results, retrying with simpler prompt")
        simple_prompt = (
            f"基于以下资料片段，请用中文简要回答用户问题（100-300字）：\n\n"
            f"{context}\n\n"
            f"用户问题：{question}\n\n"
            f"请直接回答，不要使用 JSON 格式。"
        )
        try:
            simple_answer = await provider.chat(
                prompt=simple_prompt,
                system_prompt="你是一个严谨的研究助手。只基于提供的资料回答，不要编造信息。",
                temperature=0.3,
            )
            if isinstance(simple_answer, str) and simple_answer.strip():
                result["answer"] = simple_answer.strip()
                result["confidence"] = 0.5  # fallback 标记较低置信度
        except Exception as retry_exc:
            logger.warning("Retry with simple prompt also failed: %s", retry_exc)

    # 补充 evidence_refs 中的 document_id/chunk_id
    enriched_refs = []
    for i, ref in enumerate(result.get("evidence_refs", [])):
        if i < len(search_results):
            if not ref.get("document_id"):
                ref["document_id"] = search_results[i]["document_id"]
            if not ref.get("chunk_id"):
                ref["chunk_id"] = search_results[i]["chunk_id"]
        enriched_refs.append(ref)

    result["evidence_refs"] = enriched_refs

    # 如果没有检索结果，降低置信度
    if not search_results:
        result["confidence"] = 0.0
        result["answer"] = "资料中未找到相关信息，无法基于现有资料回答此问题。"

    return result


async def generate_synthesis(
    db: AsyncSession,
    session: StudySession,
) -> dict:
    """生成阶段性总结。"""
    provider = get_llm_provider()
    doc_ids = await get_session_document_ids(db, session)

    if not doc_ids:
        raise ValueError("请先添加研究资料")

    # 收集 accepted Notes
    notes_stmt = (
        select(KnowledgeNote)
        .where(
            KnowledgeNote.study_session_id == session.id,
            KnowledgeNote.status == NoteStatus.ACCEPTED,
        )
    )
    notes_result = await db.execute(notes_stmt)
    accepted_notes = notes_result.scalars().all()

    # 收集 Document 元数据
    docs_stmt = select(Document).where(Document.id.in_(doc_ids))
    docs_result = await db.execute(docs_stmt)
    docs = docs_result.scalars().all()

    # 组装上下文
    notes_text = ""
    if accepted_notes:
        for n in accepted_notes:
            notes_text += f"- **{n.title}**: {n.claim}\n  {n.summary or ''}\n\n"
    else:
        notes_text = "（尚未确认任何 Knowledge Note）\n"

    docs_text = "\n".join(
        [f"- {d.title or '未命名'} (ID: {d.id})" for d in docs[:20]]
    )

    reading_map_text = ""
    if session.reading_map and session.reading_map.get("core_concepts"):
        concepts = session.reading_map["core_concepts"]
        reading_map_text = "\n".join(
            [f"- {c.get('name', '')}: {c.get('description', '')}" for c in concepts]
        )

    system_prompt = (
        "你是一个专业的研究综合助手。请基于提供的 Knowledge Notes 和资料列表，"
        "生成一份结构化的阶段性总结。总结应该帮助用户理解当前研究的整体面貌。"
        "请用 Markdown 格式返回，包含指定的章节。"
    )
    prompt = (
        f"## 研究项目\n{_format_docs([{'name': session.name, 'goal': session.goal or '未指定目标'}])}\n\n"
        f"## 已确认的 Knowledge Notes\n\n{notes_text}\n\n"
        f"## 资料列表（共 {len(docs)} 份）\n\n{docs_text}\n\n"
        f"## 核心概念\n\n{reading_map_text}\n\n"
        f"请生成 Markdown 格式的阶段总结，包含以下章节：\n"
        f"1. ## 主题概述\n"
        f"2. ## 核心观点\n"
        f"3. ## 资料对比\n"
        f"4. ## 未解决问题\n"
        f"5. ## 后续学习建议\n\n"
        f"注：如果 Notes 为空，请基于资料列表和核心概念生成较简略的总结。"
    )

    # synthesis 返回 Markdown，不使用结构化 JSON
    synthesis_text = await provider.chat(
        prompt=prompt,
        system_prompt=system_prompt,
        temperature=0.3,
    )

    if isinstance(synthesis_text, str):
        final_text = synthesis_text
    elif hasattr(synthesis_text, "model_dump"):
        final_text = str(synthesis_text.model_dump())
    else:
        final_text = str(synthesis_text)

    # 存储到 session
    session.synthesis = final_text

    # 自动更新状态
    if session.status in (SessionStatus.PLANNING, SessionStatus.ACTIVE):
        session.status = SessionStatus.SYNTHESIZING

    await db.commit()

    return {
        "synthesis": final_text,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def _try_parse_json_to_reading_map(
    text: str, doc_texts: list[dict]
) -> dict | None:
    """尝试把 LLM 非 JSON 模式的返回文本解析为 ReadingMapOutput 结构。

    返回解析后的 dict，失败时返回 None。
    """
    import json as _json

    # 尝试提取 JSON（处理 markdown 代码块包裹）
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.split("\n")
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines)

    try:
        data = _json.loads(cleaned)
    except _json.JSONDecodeError:
        logger.debug("Retry response is not valid JSON, cannot parse")
        return None

    if not isinstance(data, dict):
        return None

    # ---- 解包 JSON Schema 包装层 ----
    # LLM 有时会误把 JSON Schema 的 {"properties": {...}} 当作输出格式，
    # 实际数据被放在 properties 下面，需要先解包。
    if "properties" in data and isinstance(data.get("properties"), dict):
        inner = data["properties"]
        # 确认 inner 中包含业务字段（而非仅有 JSON Schema 元信息）
        if any(k in inner for k in ("reading_order", "readingOrder", "recommended_order",
                                     "core_concepts", "coreConcepts", "concepts")):
            logger.debug("Unwrapped JSON Schema 'properties' wrapper from LLM response")
            data = inner

    # 提取 reading_order（LLM 可能使用多种 key 名）
    reading_order = data.get("reading_order", [])
    if not reading_order:
        for alt_key in ("readingOrder", "recommended_order", "recommendedOrder",
                        "recommendations", "order", "reading_order"):
            reading_order = data.get(alt_key, [])
            if reading_order:
                break

    # 提取 core_concepts（LLM 可能使用多种 key 名）
    core_concepts = data.get("core_concepts", [])
    if not core_concepts:
        for alt_key in ("coreConcepts", "concepts", "key_concepts",
                        "keyConcepts", "main_concepts", "core_concepts"):
            core_concepts = data.get(alt_key, [])
            if core_concepts:
                break

    # 确保 reading_order 中每项都有基本字段
    normalized_order = []
    for item in reading_order:
        if isinstance(item, dict):
            normalized_order.append({
                "title": item.get("title", item.get("name", "未知")),
                "reason": item.get("reason", item.get("description", "")),
                "priority": item.get("priority", item.get("index", len(normalized_order) + 1)),
                "document_id": item.get("document_id", ""),
            })
        elif isinstance(item, str):
            normalized_order.append({"title": item, "reason": "", "priority": len(normalized_order) + 1})

    # 确保 core_concepts 中每项都有 name 和 description
    normalized_concepts = []
    for item in core_concepts:
        if isinstance(item, dict):
            normalized_concepts.append({
                "name": item.get("name", item.get("title", "未知")),
                "description": item.get("description", item.get("desc", "")),
                "related_documents": item.get("related_documents", []),
            })
        elif isinstance(item, str):
            normalized_concepts.append({"name": item, "description": ""})

    try:
        validated = ReadingMapOutput(
            reading_order=normalized_order,
            core_concepts=normalized_concepts,
            estimated_reading_time=data.get("estimated_reading_time", data.get("estimatedReadingTime", "")),
            suggested_approach=data.get("suggested_approach", data.get("suggestedApproach", "")),
        )
        result = validated.model_dump()
        # 如果 reading_order 和 core_concepts 依然为空，说明没有解析出有效内容
        if not result.get("reading_order") and not result.get("core_concepts"):
            return None
        return result
    except Exception:
        logger.debug("Failed to validate parsed reading map against schema", exc_info=True)
        return None


def _format_docs(items: list[dict]) -> str:
    """将文档列表格式化为文本。"""
    return "\n".join(
        [
            f"{i + 1}. {item.get('title', item.get('name', '未命名'))}"
            + (f" — {item.get('preview', '')}" if "preview" in item else "")
            for i, item in enumerate(items)
        ]
    )
