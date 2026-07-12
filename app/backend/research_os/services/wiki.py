"""Wiki 服务 —— Wiki Patch 生成、LLM 驱动的知识更新建议。"""

import json
import logging
from typing import Optional

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from research_os.models.knowledge_note import KnowledgeNote, NoteStatus
from research_os.models.study_session import StudySession
from research_os.models.wiki_page import WikiPage
from research_os.models.wiki_patch import PatchOperation, PatchStatus, WikiPatch
from research_os.services.llm import get_llm_provider

logger = logging.getLogger(__name__)


# ---- Pydantic schemas for LLM structured output ----


class WikiPatchItem(BaseModel):
    """单个 Wiki Patch 建议。"""
    operation: str = Field(description="create, update, or link")
    target_page_title: Optional[str] = Field(
        default=None, description="建议的页面标题（operation=create 时必填）"
    )
    target_page_id: Optional[str] = Field(
        default=None, description="目标页面 ID（operation=update/link 时填充）"
    )
    proposed_changes: dict = Field(
        default_factory=dict, description="变更内容（summary, body, related_pages 等字段）"
    )
    evidence_refs: list[dict] = Field(
        default_factory=list, description="证据引用列表"
    )
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class WikiPatchOutput(BaseModel):
    """LLM 生成的多个 Wiki Patch 列表。"""
    patches: list[WikiPatchItem] = Field(default_factory=list)
    analysis: str = Field(default="", description="Agent 对 Notes 的简要分析")


# ---- Service functions ----


async def generate_patch_for_page(
    db: AsyncSession,
    wiki_page: WikiPage,
) -> list[WikiPatch]:
    """为单个 WikiPage 生成更新建议。

    收集所有 accepted Knowledge Notes，与当前页面内容对比，让 LLM 判断是否需要更新。
    """
    # 获取所有 accepted Notes（不限 Session）
    stmt = (
        select(KnowledgeNote)
        .where(KnowledgeNote.status == NoteStatus.ACCEPTED)
        .order_by(KnowledgeNote.updated_at.desc())
        .limit(50)
    )
    result = await db.execute(stmt)
    all_notes = result.scalars().all()

    if not all_notes:
        logger.info("No accepted Knowledge Notes found, skip patch generation")
        return []

    # 获取所有已完成的 Study Session synthesis 文本
    session_stmt = (
        select(StudySession)
        .where(StudySession.synthesis.isnot(None))
        .order_by(StudySession.updated_at.desc())
        .limit(10)
    )
    session_result = await db.execute(session_stmt)
    sessions = session_result.scalars().all()

    # 构造 LLM 上下文
    notes_context = _format_notes_context(all_notes)
    synthesis_context = _format_synthesis_context(sessions)

    system_prompt = _get_wiki_system_prompt()
    prompt = f"""请分析以下 Knowledge Notes 和 Study Session 结论，为 Wiki 页面「{wiki_page.title}」生成更新建议。

## 当前 Wiki 页面内容

**标题**: {wiki_page.title}
**分类**: {wiki_page.category}
**摘要**: {wiki_page.summary or "（无）"}
**正文**: {wiki_page.body or "（无）"}

## Knowledge Notes（所有已确认）

{notes_context}

## Study Session 结论

{synthesis_context}

## 任务

请基于 Notes 和 Session 结论，判断是否需要更新或扩展这个 Wiki 页面。
如果需要更新，生成 update 类型的 patch。
如果 Notes 中提到了与当前页面相关但尚未链接的其他概念，生成 link 类型的 patch。
如果不需要更新，返回空的 patches 数组。"""

    provider = get_llm_provider()
    try:
        output = await provider.chat(
            prompt=prompt,
            system_prompt=system_prompt,
            output_schema=WikiPatchOutput,
            temperature=0.3,
        )
    except Exception as exc:
        logger.error("LLM patch generation failed: %s", exc)
        raise

    if not output.patches:
        return []

    # 创建 WikiPatch 记录
    patches = []
    for item in output.patches:
        try:
            op = PatchOperation(item.operation)
        except ValueError:
            logger.warning("Unknown patch operation: %s, skipping", item.operation)
            continue

        # link 操作需要连接两个已有页面
        if op == PatchOperation.LINK:
            if item.proposed_changes.get("from_page_id"):
                # from_page_id 应该设为当前页面
                pass
            elif item.proposed_changes.get("to_page_id"):
                # 确保 to_page_id 存在
                pass

        patch = WikiPatch(
            target_page_id=wiki_page.id if op != PatchOperation.CREATE else item.target_page_id,
            target_page_title=item.target_page_title or (
                wiki_page.title if op == PatchOperation.UPDATE else None
            ),
            operation=op,
            proposed_changes=item.proposed_changes,
            evidence_refs=item.evidence_refs,
            confidence=item.confidence,
            status=PatchStatus.PENDING,
        )
        db.add(patch)
        patches.append(patch)

    if patches:
        await db.flush()

    return patches


async def generate_wiki_patches_for_session(
    db: AsyncSession,
    session: StudySession,
) -> list[WikiPatch]:
    """从 Study Session 的 Notes + synthesis 批量生成 Wiki Patch。

    生成流程：
    1. 收集 Session 中所有 accepted Notes
    2. 读取 Session 的 synthesis
    3. 获取所有已有 WikiPage 摘要
    4. 调用 LLM 批量生成 create/update/link patch
    """
    # 获取 Session 下的 accepted Notes
    stmt = (
        select(KnowledgeNote)
        .where(
            KnowledgeNote.study_session_id == session.id,
            KnowledgeNote.status == NoteStatus.ACCEPTED,
        )
        .order_by(KnowledgeNote.confidence.desc())
    )
    result = await db.execute(stmt)
    notes = result.scalars().all()

    if not notes:
        raise ValueError("请先确认至少一条 Knowledge Note")

    # 获取所有已有 WikiPage（供 LLM 判断是创建还是更新）
    pages_stmt = select(WikiPage).order_by(WikiPage.updated_at.desc())
    pages_result = await db.execute(pages_stmt)
    existing_pages = pages_result.scalars().all()
    existing_pages_context = _format_existing_pages(existing_pages)

    # 构造 LLM 上下文
    notes_context = _format_notes_context(notes)
    synthesis_text = session.synthesis or "（无）"

    system_prompt = _get_wiki_system_prompt()
    prompt = f"""请分析以下 Knowledge Notes 和 Study Session 结论，生成 Wiki 更新建议。

## Study Session

**名称**: {session.name}
**目标**: {session.goal or "（无）"}

## 阶段总结

{synthesis_text}

## Knowledge Notes（已确认）

{notes_context}

## 已有 Wiki 页面

{existing_pages_context if existing_pages_context else "（暂无已有 Wiki 页面）"}

## 任务

请生成以下类型的 Wiki Patch：
1. **create**: 从 Notes 中提取值得成为独立知识实体的概念，如果已有 Wiki 中没有对应页面，建议创建
2. **update**: 如果 Notes 中包含了与已有 Wiki 页面相关的新证据或观点，建议更新
3. **link**: 如果 Notes 揭示了概念之间的隐含关联，建议添加双链

每个 Patch 必须包含 evidence_refs（引用 knowledge_note_id）。
置信度 confidence 根据证据充分程度设置（0.0-1.0）。
如果 Notes 质量不足，返回空的 patches 数组。"""

    provider = get_llm_provider()
    try:
        output = await provider.chat(
            prompt=prompt,
            system_prompt=system_prompt,
            output_schema=WikiPatchOutput,
            temperature=0.3,
        )
    except Exception as exc:
        logger.error("LLM patch generation failed: %s", exc)
        raise

    if not output.patches:
        return []

    # 创建 WikiPatch 记录
    patches = []
    for item in output.patches:
        try:
            op = PatchOperation(item.operation)
        except ValueError:
            logger.warning("Unknown patch operation: %s, skipping", item.operation)
            continue

        # 确定 target_page_id（update/link 时）
        target_page_id = item.target_page_id
        if op in (PatchOperation.UPDATE, PatchOperation.LINK) and item.target_page_title:
            # 根据 title 匹配已有 WikiPage
            matched = next(
                (p for p in existing_pages if p.title.lower() == item.target_page_title.lower()),
                None,
            )
            if matched:
                target_page_id = matched.id
            elif op == PatchOperation.LINK:
                # link 需要两个页面都存在
                from_id = item.proposed_changes.get("from_page_id")
                to_id = item.proposed_changes.get("to_page_id")
                if from_id:
                    target_page_id = from_id
                if to_id:
                    # 对于 link 操作，target_page_id 设为 from_page_id
                    # to_page_id 保存在 proposed_changes 中
                    pass

        patch = WikiPatch(
            target_page_id=target_page_id,
            target_page_title=item.target_page_title,
            operation=op,
            proposed_changes=item.proposed_changes,
            evidence_refs=item.evidence_refs,
            confidence=item.confidence,
            source_session_id=session.id,
            status=PatchStatus.PENDING,
        )
        db.add(patch)
        patches.append(patch)

    if patches:
        await db.flush()

    return patches


# ---- Prompt helpers ----


def _get_wiki_system_prompt() -> str:
    return """你是一个知识管理 Agent，负责从研究笔记中提取结构化知识，维护一个长期知识 Wiki。

你的职责：
1. 判断哪些概念值得成为独立的 Wiki 页面（定义清晰、有足够证据、有长期参考价值）
2. 判断哪些已有 Wiki 页面需要更新（有新证据、新观点、新发现）
3. 发现概念之间的隐含关联

质量标准：
- 每个 Patch 必须带 evidence_refs（引用 knowledge_note_id），不可凭空生成
- 创建新页面时，title 应简洁明确（如 "Agent Memory"而非 "关于 Agent Memory 的研究"）
- 更新已有页面时，提供具体的新增/修改内容
- 检查是否已有同名页面，避免创建重复概念
- confidence 反映证据充分程度：多篇独立 Note 支持同一观点 > 单篇 Note 的孤立说法"""


def _format_notes_context(notes: list[KnowledgeNote]) -> str:
    """将 Knowledge Notes 列表格式化为 LLM 输入文本。"""
    lines = []
    for i, note in enumerate(notes, 1):
        lines.append(f"### Note {i}: {note.title}")
        lines.append(f"**论点**: {note.claim}")
        if note.summary:
            lines.append(f"**详细**: {note.summary}")
        if note.evidence_refs:
            lines.append(f"**证据引用**: {json.dumps(note.evidence_refs, ensure_ascii=False)}")
        lines.append(f"**置信度**: {note.confidence:.0%}")
        lines.append(f"**Note ID**: {note.id}")
        lines.append("")
    return "\n".join(lines)


def _format_synthesis_context(sessions: list[StudySession]) -> str:
    """将 Study Session 结论格式化为 LLM 输入文本。"""
    if not sessions:
        return "（无）"
    lines = []
    for s in sessions:
        if s.synthesis:
            # 截断过长的 synthesis
            text = s.synthesis
            if len(text) > 2000:
                text = text[:2000] + "..."
            lines.append(f"### {s.name}")
            lines.append(text)
            lines.append("")
    return "\n".join(lines) if lines else "（无）"


def _format_existing_pages(pages: list[WikiPage]) -> str:
    """将已有 WikiPage 列表格式化为 LLM 输入文本。"""
    if not pages:
        return ""
    lines = ["| 标题 | 分类 | 摘要 |", "|------|------|------|"]
    for p in pages:
        summary = (p.summary or "")[:100]
        lines.append(f"| {p.title} | {p.category} | {summary} |")
    return "\n".join(lines)
