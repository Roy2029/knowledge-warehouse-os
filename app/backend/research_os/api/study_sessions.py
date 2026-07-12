"""Study Session API —— 专题研究项目管理 + 阅读地图、问答、总结。"""

import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from research_os.api.schemas import (
    AskRequest,
    AskResponse,
    KnowledgeNoteCreate,
    KnowledgeNoteResponse,
    KnowledgeNoteUpdate,
    StudySessionAddDocumentsRequest,
    StudySessionCreate,
    StudySessionDetailResponse,
    StudySessionDocRef,
    StudySessionResponse,
    StudySessionTopicRef,
    StudySessionUpdate,
    SynthesisResponse,
)
from research_os.models.base import get_db
from research_os.models.chunk import Chunk
from research_os.models.document import Document
from research_os.models.knowledge_note import KnowledgeNote, NoteStatus
from research_os.models.source import Source
from research_os.models.study_session import (
    SessionStatus,
    StudySession,
    StudySessionDocument,
    StudySessionTopic,
    is_valid_transition,
)
from research_os.models.topic import Topic, TopicDocument
from research_os.services.study import (
    ask_question,
    generate_reading_map,
    generate_synthesis,
)
from research_os.services.wiki import generate_wiki_patches_for_session

logger = logging.getLogger(__name__)

router = APIRouter(tags=["study-sessions"])


# ---- Study Session CRUD ----


@router.post("/study-sessions", response_model=StudySessionResponse, status_code=201)
async def create_session(
    body: StudySessionCreate,
    db: AsyncSession = Depends(get_db),
):
    """创建 Study Session。"""
    session = StudySession(
        name=body.name,
        goal=body.goal,
        status=SessionStatus.PLANNING,
    )
    db.add(session)
    await db.flush()

    # 收集所有要关联的 document_id
    all_doc_ids: set[str] = set(body.document_ids)

    # 从 source_ids 解析 document_ids
    if body.source_ids:
        source_doc_stmt = select(Document.id).where(
            Document.source_id.in_(body.source_ids)
        )
        source_doc_result = await db.execute(source_doc_stmt)
        all_doc_ids.update(row[0] for row in source_doc_result.all())

    # 从 collection_ids 解析 document_ids
    if body.collection_ids:
        collection_doc_ids = await _resolve_collections_to_document_ids(
            db, body.collection_ids
        )
        all_doc_ids.update(collection_doc_ids)

    # 关联 Topic
    if body.topic_ids:
        # 验证 Topic 存在
        topic_stmt = select(Topic).where(Topic.id.in_(body.topic_ids))
        topic_result = await db.execute(topic_stmt)
        existing_topic_ids = {t.id for t in topic_result.scalars().all()}
        for tid in body.topic_ids:
            if tid not in existing_topic_ids:
                raise HTTPException(422, f"Topic {tid} 不存在")
            db.add(StudySessionTopic(study_session_id=session.id, topic_id=tid))

    # 直接关联 Document
    if all_doc_ids:
        doc_stmt = select(Document).where(Document.id.in_(all_doc_ids))
        doc_result = await db.execute(doc_stmt)
        existing_doc_ids = {d.id for d in doc_result.scalars().all()}
        for did in all_doc_ids:
            if did not in existing_doc_ids:
                raise HTTPException(422, f"Document {did} 不存在")
            db.add(StudySessionDocument(study_session_id=session.id, document_id=did))

    await db.commit()
    await db.refresh(session)

    return _to_session_response(session)


@router.get("/study-sessions", response_model=list[StudySessionResponse])
async def list_sessions(
    status: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    """列出 Study Session。"""
    stmt = select(StudySession)
    if status:
        try:
            SessionStatus(status)  # validate
            stmt = stmt.where(StudySession.status == status)
        except ValueError:
            raise HTTPException(422, f"无效的状态: {status}")
    stmt = stmt.order_by(StudySession.created_at.desc())
    result = await db.execute(stmt)
    sessions = result.scalars().all()
    return [_to_session_response(s) for s in sessions]


@router.get("/study-sessions/{session_id}", response_model=StudySessionDetailResponse)
async def get_session(
    session_id: str,
    db: AsyncSession = Depends(get_db),
):
    """获取 Study Session 详情。"""
    session = await _get_session_or_404(db, session_id)

    # Eager load 关联
    stmt = (
        select(StudySession)
        .options(
            selectinload(StudySession.topics).selectinload(Topic.documents),
            selectinload(StudySession.documents),
            selectinload(StudySession.notes),
        )
        .where(StudySession.id == session_id)
    )
    result = await db.execute(stmt)
    session_full = result.scalar_one()

    resp = _to_session_response(session_full)

    # 构建 Topic 引用
    topics = []
    seen_doc_ids: set[str] = set()
    for topic in session_full.topics:
        topics.append(
            StudySessionTopicRef(
                id=topic.id,
                name=topic.name,
                document_count=len(topic.documents),
            )
        )
        for doc in topic.documents:
            seen_doc_ids.add(doc.id)

    # 构建 Document 引用
    docs = []
    for doc in session_full.documents:
        seen_doc_ids.add(doc.id)

    # 取所有涉及其中的 document
    all_doc_ids = list(seen_doc_ids)
    if all_doc_ids:
        doc_stmt = (
            select(Document)
            .options(selectinload(Document.source))
            .where(Document.id.in_(all_doc_ids))
        )
        doc_result = await db.execute(doc_stmt)
        doc_map = {d.id: d for d in doc_result.scalars().all()}
        for did in all_doc_ids:
            d = doc_map.get(did)
            if d:
                docs.append(
                    StudySessionDocRef(
                        id=d.id,
                        title=d.title,
                        source_title=d.source.title if d.source else None,
                    )
                )

    return StudySessionDetailResponse(
        **resp.model_dump(),
        topics=topics,
        documents=docs,
    )


@router.patch("/study-sessions/{session_id}", response_model=StudySessionResponse)
async def update_session(
    session_id: str,
    body: StudySessionUpdate,
    db: AsyncSession = Depends(get_db),
):
    """更新 Study Session。"""
    session = await _get_session_or_404(db, session_id)

    if body.name is not None:
        session.name = body.name
    if body.goal is not None:
        session.goal = body.goal
    if body.status is not None:
        if not is_valid_transition(session.status.value, body.status):
            raise HTTPException(
                422,
                f"不能从 {session.status.value} 转到 {body.status}",
            )
        if body.status == "completed":
            session.completed_at = datetime.now(timezone.utc).isoformat()
        session.status = SessionStatus(body.status)

    await db.commit()
    await db.refresh(session)
    return _to_session_response(session)


@router.delete("/study-sessions/{session_id}", status_code=204)
async def delete_session(
    session_id: str,
    db: AsyncSession = Depends(get_db),
):
    """删除 Study Session（任何状态均可删除）。

    按依赖顺序删除：先删关联表，再删主表。
    """
    from sqlalchemy import delete as sa_delete

    session = await _get_session_or_404(db, session_id)

    try:
        # 1. 删除 Topic 关联
        await db.execute(
            sa_delete(StudySessionTopic).where(StudySessionTopic.study_session_id == session_id)
        )
        # 2. 删除 Document 关联
        await db.execute(
            sa_delete(StudySessionDocument).where(StudySessionDocument.study_session_id == session_id)
        )
        # 3. 删除 Knowledge Notes
        await db.execute(
            sa_delete(KnowledgeNote).where(KnowledgeNote.study_session_id == session_id)
        )
        # 4. 删除主表
        await db.delete(session)
        await db.commit()
    except Exception:
        logger.exception("Failed to delete study session %s", session_id)
        await db.rollback()
        raise HTTPException(500, f"删除 Study Session 失败，可能存在数据一致性问题: {session_id}")


# ---- Document Association ----


@router.post("/study-sessions/{session_id}/documents")
async def add_session_documents(
    session_id: str,
    body: StudySessionAddDocumentsRequest,
    db: AsyncSession = Depends(get_db),
):
    """批量添加文档关联到 Session。幂等：已存在的关联会被跳过。

    支持两种输入方式：
    - document_ids: 直接指定 Document ID
    - source_ids: 指定 Source ID，后端自动解析为 Source 下所有 Document
    两种方式可同时使用，结果去重。
    """
    session = await _get_session_or_404(db, session_id)

    # 收集所有要添加的 document_id
    all_doc_ids: set[str] = set(body.document_ids)

    # 从 source_ids 解析 document_ids
    if body.source_ids:
        source_doc_stmt = select(Document.id).where(
            Document.source_id.in_(body.source_ids)
        )
        source_doc_result = await db.execute(source_doc_stmt)
        all_doc_ids.update(row[0] for row in source_doc_result.all())

    # 从 collection_ids 解析 document_ids
    if body.collection_ids:
        collection_doc_ids = await _resolve_collections_to_document_ids(
            db, body.collection_ids
        )
        all_doc_ids.update(collection_doc_ids)

    if not all_doc_ids:
        raise HTTPException(422, "document_ids、source_ids 和 collection_ids 均为空，至少需要提供一个")

    # 验证所有 document_id 存在
    doc_stmt = select(Document.id).where(Document.id.in_(all_doc_ids))
    doc_result = await db.execute(doc_stmt)
    existing_doc_ids = {row[0] for row in doc_result.all()}
    for did in all_doc_ids:
        if did not in existing_doc_ids:
            raise HTTPException(422, f"Document {did} 不存在")

    # 获取已有关联
    existing_stmt = select(StudySessionDocument.document_id).where(
        StudySessionDocument.study_session_id == session_id,
        StudySessionDocument.document_id.in_(all_doc_ids),
    )
    existing_result = await db.execute(existing_stmt)
    existing = {row[0] for row in existing_result.all()}

    added = 0
    for did in all_doc_ids:
        if did not in existing:
            db.add(StudySessionDocument(study_session_id=session_id, document_id=did))
            added += 1

    await db.commit()
    return {"added_count": added}


@router.delete(
    "/study-sessions/{session_id}/documents/{document_id}",
    status_code=204,
)
async def remove_session_document(
    session_id: str,
    document_id: str,
    db: AsyncSession = Depends(get_db),
):
    """移除 Session 与单个文档的关联。不删除 Document 本身。"""
    await _get_session_or_404(db, session_id)

    from sqlalchemy import delete as sa_delete

    result = await db.execute(
        sa_delete(StudySessionDocument).where(
            StudySessionDocument.study_session_id == session_id,
            StudySessionDocument.document_id == document_id,
        )
    )
    await db.commit()

    if result.rowcount == 0:
        raise HTTPException(404, "该文档关联不存在")


# ---- Knowledge Note CRUD ----


@router.get(
    "/study-sessions/{session_id}/notes",
    response_model=list[KnowledgeNoteResponse],
)
async def list_notes(
    session_id: str,
    status: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    """获取 Session 下的 Knowledge Note 列表。"""
    await _get_session_or_404(db, session_id)  # 验证 Session 存在

    stmt = select(KnowledgeNote).where(KnowledgeNote.study_session_id == session_id)
    if status:
        try:
            NoteStatus(status)
            stmt = stmt.where(KnowledgeNote.status == status)
        except ValueError:
            raise HTTPException(422, f"无效的状态: {status}")
    stmt = stmt.order_by(KnowledgeNote.created_at.desc())
    result = await db.execute(stmt)
    return list(result.scalars().all())


@router.post(
    "/study-sessions/{session_id}/notes",
    response_model=KnowledgeNoteResponse,
    status_code=201,
)
async def create_note(
    session_id: str,
    body: KnowledgeNoteCreate,
    db: AsyncSession = Depends(get_db),
):
    """创建 Knowledge Note。"""
    await _get_session_or_404(db, session_id)  # 验证 Session 存在

    # 验证 evidence_refs 中的 document_id 和 chunk_id 在 Session 范围内
    if body.evidence_refs:
        await _validate_evidence_scope(db, session_id, body.evidence_refs)

    note = KnowledgeNote(
        study_session_id=session_id,
        title=body.title,
        claim=body.claim,
        summary=body.summary,
        evidence_refs=body.evidence_refs or [],
        confidence=body.confidence,
        status=NoteStatus.DRAFT,
    )
    db.add(note)
    await db.commit()
    await db.refresh(note)
    return note


@router.get("/notes/{note_id}", response_model=KnowledgeNoteResponse)
async def get_note(
    note_id: str,
    db: AsyncSession = Depends(get_db),
):
    """获取单个 Knowledge Note。"""
    note = await db.get(KnowledgeNote, note_id)
    if not note:
        raise HTTPException(404, "Knowledge Note 不存在")
    return note


@router.patch("/notes/{note_id}", response_model=KnowledgeNoteResponse)
async def update_note(
    note_id: str,
    body: KnowledgeNoteUpdate,
    db: AsyncSession = Depends(get_db),
):
    """更新 Knowledge Note。"""
    note = await db.get(KnowledgeNote, note_id)
    if not note:
        raise HTTPException(404, "Knowledge Note 不存在")

    if body.title is not None:
        note.title = body.title
    if body.claim is not None:
        note.claim = body.claim
    if body.summary is not None:
        note.summary = body.summary
    if body.evidence_refs is not None:
        # 验证 evidence_refs 在 Session 范围内
        await _validate_evidence_scope(db, note.study_session_id, body.evidence_refs)
        note.evidence_refs = body.evidence_refs
    if body.confidence is not None:
        note.confidence = body.confidence
    if body.status is not None:
        note.status = NoteStatus(body.status)

    await db.commit()
    await db.refresh(note)
    return note


@router.delete("/notes/{note_id}", status_code=204)
async def delete_note(
    note_id: str,
    db: AsyncSession = Depends(get_db),
):
    """删除 Knowledge Note（仅限 draft）。"""
    note = await db.get(KnowledgeNote, note_id)
    if not note:
        raise HTTPException(404, "Knowledge Note 不存在")

    if note.status != NoteStatus.DRAFT:
        raise HTTPException(422, "只能删除 draft 状态的 Knowledge Note")

    await db.delete(note)
    await db.commit()


# ---- Reading Map ----


@router.post("/study-sessions/{session_id}/reading-map")
async def create_reading_map(
    session_id: str,
    db: AsyncSession = Depends(get_db),
):
    """生成阅读地图。"""
    session = await _get_session_or_404(db, session_id)
    try:
        result = await generate_reading_map(db, session)
        return result
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except Exception as exc:
        logger.exception("Reading map generation failed for session %s: %s", session_id, exc)
        raise HTTPException(500, f"阅读地图生成失败: {exc}")


# ---- Q&A ----


@router.post(
    "/study-sessions/{session_id}/ask",
    response_model=AskResponse,
)
async def ask(
    session_id: str,
    body: AskRequest,
    db: AsyncSession = Depends(get_db),
):
    """在 Session 范围内问答。"""
    session = await _get_session_or_404(db, session_id)
    try:
        result = await ask_question(db, session, body.question)
        return AskResponse(**result)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except Exception as exc:
        logger.exception("Q&A failed for session %s: %s", session_id, exc)
        raise HTTPException(500, f"问答失败: {exc}")


# ---- Synthesis ----


@router.post(
    "/study-sessions/{session_id}/synthesis",
    response_model=SynthesisResponse,
)
async def create_synthesis(
    session_id: str,
    db: AsyncSession = Depends(get_db),
):
    """生成阶段性总结。"""
    session = await _get_session_or_404(db, session_id)
    try:
        result = await generate_synthesis(db, session)
        return SynthesisResponse(**result)
    except ValueError as exc:
        raise HTTPException(422, str(exc))


# ---- Wiki Patch 生成 ----


@router.post("/study-sessions/{session_id}/generate-wiki-patches")
async def generate_wiki_patches(
    session_id: str,
    db: AsyncSession = Depends(get_db),
):
    """从 Study Session 的 Notes + synthesis 批量生成 Wiki Patch。"""
    session = await _get_session_or_404(db, session_id)
    try:
        patches = await generate_wiki_patches_for_session(db, session)
        await db.commit()

        patch_summary = []
        for patch in patches:
            patch_summary.append({
                "id": patch.id,
                "operation": patch.operation.value,
                "target_page_title": patch.target_page_title,
                "confidence": patch.confidence,
            })

        return {
            "message": f"生成了 {len(patches)} 个 Wiki Patch",
            "patch_count": len(patches),
            "patches": patch_summary,
        }
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except Exception as exc:
        raise HTTPException(500, f"Wiki Patch 生成失败: {exc}")


# ---- Helpers ----


async def _validate_evidence_scope(
    db: AsyncSession,
    session_id: str,
    evidence_refs: list[dict],
) -> None:
    """验证 evidence_refs 中的 document_id 和 chunk_id 属于该 Session 的范围。

    文档必须直接关联到 Session（StudySessionDocument）或通过 Topic 间接关联
    （StudySessionTopic → TopicDocument）。Chunk 必须属于指定的 document。
    """
    # 收集所有 document_id
    doc_ids = set()
    chunk_doc_pairs: list[tuple[str, str]] = []  # (chunk_id, document_id)
    for ref in evidence_refs:
        did = ref.get("document_id")
        if did:
            doc_ids.add(did)
        cid = ref.get("chunk_id")
        if cid:
            # chunk 引用的 document 要么在 ref.document_id 中，要么在单独字段
            chunk_doc_id = ref.get("document_id")
            if chunk_doc_id:
                chunk_doc_pairs.append((cid, chunk_doc_id))

    if not doc_ids and not chunk_doc_pairs:
        return  # 没有需要验证的引用

    # 获取 Session 范围内的所有 document_id
    # 1) 直接关联: StudySessionDocument
    sdoc_stmt = select(StudySessionDocument.document_id).where(
        StudySessionDocument.study_session_id == session_id
    )
    sdoc_result = await db.execute(sdoc_stmt)
    scoped_doc_ids = {row[0] for row in sdoc_result.all()}

    # 2) 间接关联: StudySessionTopic → TopicDocument
    topic_stmt = (
        select(TopicDocument.document_id)
        .join(StudySessionTopic, StudySessionTopic.topic_id == TopicDocument.topic_id)
        .where(StudySessionTopic.study_session_id == session_id)
    )
    topic_result = await db.execute(topic_stmt)
    scoped_doc_ids.update(row[0] for row in topic_result.all())

    # 验证 document_id
    for did in doc_ids:
        if did not in scoped_doc_ids:
            raise HTTPException(
                422,
                f"evidence_refs 中的 document_id {did} 不在当前 Study Session 的范围内",
            )

    # 验证 chunk_id 属于声明的 document
    if chunk_doc_pairs:
        all_chunk_ids = [cid for cid, _ in chunk_doc_pairs]
        chunk_stmt = select(Chunk.id, Chunk.document_id).where(Chunk.id.in_(all_chunk_ids))
        chunk_result = await db.execute(chunk_stmt)
        chunk_map: dict[str, str] = {row[0]: row[1] for row in chunk_result.all()}

        for cid, expected_doc_id in chunk_doc_pairs:
            actual_doc_id = chunk_map.get(cid)
            if actual_doc_id is None:
                raise HTTPException(422, f"evidence_refs 中的 chunk_id {cid} 不存在")
            if actual_doc_id != expected_doc_id:
                raise HTTPException(
                    422,
                    f"evidence_refs 中的 chunk_id {cid} 不属于 document_id {expected_doc_id}",
                )
            # 同时验证 chunk 所属的 document 在 scope 内
            if actual_doc_id not in scoped_doc_ids:
                raise HTTPException(
                    422,
                    f"evidence_refs 中的 chunk {cid} 所属 document 不在当前 Study Session 范围内",
                )


async def _get_session_or_404(db: AsyncSession, session_id: str) -> StudySession:
    session = await db.get(StudySession, session_id)
    if not session:
        raise HTTPException(404, "Study Session 不存在")
    return session


async def _resolve_collections_to_document_ids(
    db: AsyncSession, collection_ids: list[str]
) -> set[str]:
    """将 Collection ID 列表解析为 Document ID 集合。

    通过 source → document 链路，收集所有属于指定 Collection 的 Document ID。
    """
    if not collection_ids:
        return set()

    # 验证 Collection 存在
    from research_os.models.collection import Collection

    col_stmt = select(Collection.id).where(Collection.id.in_(collection_ids))
    col_result = await db.execute(col_stmt)
    existing_col_ids = {row[0] for row in col_result.all()}
    for cid in collection_ids:
        if cid not in existing_col_ids:
            raise HTTPException(422, f"Collection {cid} 不存在")

    # 获取 Collection 下所有 Document
    doc_stmt = (
        select(Document.id)
        .join(Source, Document.source_id == Source.id)
        .where(Source.collection_id.in_(collection_ids))
    )
    doc_result = await db.execute(doc_stmt)
    return {row[0] for row in doc_result.all()}


def _to_session_response(session: StudySession) -> StudySessionResponse:
    return StudySessionResponse(
        id=session.id,
        name=session.name,
        goal=session.goal,
        status=session.status.value if isinstance(session.status, SessionStatus) else str(session.status),
        reading_map=session.reading_map,
        synthesis=session.synthesis,
        topic_count=len(session.topics) if session.topics else 0,
        document_count=len(session.documents) if session.documents else 0,
        note_count=len(session.notes) if session.notes else 0,
        completed_at=session.completed_at,
        created_at=session.created_at,
        updated_at=session.updated_at,
    )
