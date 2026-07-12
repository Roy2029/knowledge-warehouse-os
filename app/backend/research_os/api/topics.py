"""Topic API 路由。"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.api.schemas import (
    TopicDetailResponse,
    TopicDocumentItem,
    TopicMergeRequest,
    TopicMoveSourcesRequest,
    TopicRemoveSourcesRequest,
    TopicResponse,
    TopicSourceItem,
    TopicUpdateRequest,
)
from research_os.models import Document, Source
from research_os.models.base import get_db
from research_os.models.chunk import Chunk
from research_os.models.topic import Topic, TopicDocument, TopicStatus

router = APIRouter(prefix="/topics", tags=["topics"])


async def _count_documents(db: AsyncSession, topic_id: str) -> int:
    stmt = select(func.count(TopicDocument.document_id)).where(
        TopicDocument.topic_id == topic_id
    )
    result = await db.execute(stmt)
    return result.scalar() or 0


def _to_response(topic: Topic, document_count: int = 0) -> TopicResponse:
    return TopicResponse(
        id=topic.id,
        collection_id=topic.collection_id,
        name=topic.name,
        description=topic.description,
        status=topic.status.value if hasattr(topic.status, "value") else topic.status,
        merged_into=topic.merged_into,
        document_count=document_count,
        created_at=topic.created_at,
        updated_at=topic.updated_at,
    )


# ---------- Topic CRUD ----------


@router.get("", response_model=list[TopicResponse])
async def list_topics(
    collection_id: str,
    status: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    """列出 Collection 下的 Topic（默认返回 candidate + accepted）。"""
    stmt = select(Topic).where(Topic.collection_id == collection_id)

    if status:
        stmt = stmt.where(Topic.status == status)
    else:
        stmt = stmt.where(Topic.status.in_([TopicStatus.CANDIDATE, TopicStatus.ACCEPTED]))

    stmt = stmt.order_by(Topic.created_at.desc())
    result = await db.execute(stmt)
    topics = result.scalars().all()

    responses = []
    for t in topics:
        count = await _count_documents(db, t.id)
        responses.append(_to_response(t, count))
    return responses


@router.get("/{topic_id}", response_model=TopicDetailResponse)
async def get_topic(
    topic_id: str,
    db: AsyncSession = Depends(get_db),
):
    """获取 Topic 详情，含关联文档列表。"""
    topic = await db.get(Topic, topic_id)
    if topic is None:
        raise HTTPException(status_code=404, detail="Topic not found")

    # 查询关联文档
    td_stmt = (
        select(TopicDocument, Document, Source)
        .join(Document, TopicDocument.document_id == Document.id)
        .join(Source, Document.source_id == Source.id)
        .where(TopicDocument.topic_id == topic_id)
        .order_by(Source.title)
    )
    result = await db.execute(td_stmt)
    rows = result.all()

    doc_items: list[TopicDocumentItem] = []
    for td, doc, src in rows:
        # Count chunks for this document
        chunk_stmt = select(func.count(Chunk.id)).where(
            Chunk.document_id == doc.id
        )
        chunk_result = await db.execute(chunk_stmt)
        chunk_count = chunk_result.scalar() or 0

        doc_items.append(
            TopicDocumentItem(
                document_id=doc.id,
                source_id=src.id,
                document_title=doc.title,
                source_title=src.title,
                chunk_count=chunk_count,
            )
        )

    doc_count = len(doc_items)
    base = _to_response(topic, doc_count)
    return TopicDetailResponse(
        **base.model_dump(),
        documents=doc_items,
    )


@router.patch("/{topic_id}", response_model=TopicResponse)
async def update_topic(
    topic_id: str,
    body: TopicUpdateRequest,
    db: AsyncSession = Depends(get_db),
):
    """更新 Topic：重命名、修改描述、变更状态。"""
    topic = await db.get(Topic, topic_id)
    if topic is None:
        raise HTTPException(status_code=404, detail="Topic not found")

    if body.name is not None:
        topic.name = body.name
    if body.description is not None:
        topic.description = body.description
    if body.status is not None:
        # 验证状态转换
        if topic.status == TopicStatus.ACCEPTED and body.status != "ignored":
            raise HTTPException(
                status_code=422,
                detail="已接受的 Topic 只能转为 ignored，不能转回 candidate",
            )
        topic.status = TopicStatus(body.status)

    await db.commit()
    await db.refresh(topic)

    count = await _count_documents(db, topic.id)
    return _to_response(topic, count)


@router.post("/{topic_id}/merge", response_model=TopicResponse)
async def merge_topic(
    topic_id: str,
    body: TopicMergeRequest,
    db: AsyncSession = Depends(get_db),
):
    """将当前 Topic 合并到目标 Topic。"""
    if topic_id == body.target_topic_id:
        raise HTTPException(status_code=422, detail="不能合并到自身")

    source_topic = await db.get(Topic, topic_id)
    if source_topic is None:
        raise HTTPException(status_code=404, detail="Source topic not found")

    target_topic = await db.get(Topic, body.target_topic_id)
    if target_topic is None:
        raise HTTPException(status_code=404, detail="Target topic not found")

    # 迁移文档关联（跳过重复）
    td_stmt = select(TopicDocument).where(TopicDocument.topic_id == topic_id)
    result = await db.execute(td_stmt)
    source_tds = result.scalars().all()

    existing_stmt = select(TopicDocument.document_id).where(
        TopicDocument.topic_id == body.target_topic_id
    )
    existing_result = await db.execute(existing_stmt)
    existing_doc_ids = set(existing_result.scalars().all())

    migrated = 0
    for td in source_tds:
        if td.document_id not in existing_doc_ids:
            db.add(
                TopicDocument(
                    topic_id=body.target_topic_id,
                    document_id=td.document_id,
                )
            )
            migrated += 1

    # 删除源 Topic 的关联
    for td in source_tds:
        await db.delete(td)

    # 标记源 Topic
    source_topic.status = TopicStatus.IGNORED
    source_topic.merged_into = body.target_topic_id

    await db.commit()
    await db.refresh(target_topic)

    count = await _count_documents(db, target_topic.id)
    return _to_response(target_topic, count)


# ---------- Source Management in Topic ----------


@router.get("/{topic_id}/sources", response_model=list[TopicSourceItem])
async def list_topic_sources(
    topic_id: str,
    db: AsyncSession = Depends(get_db),
):
    """返回 Topic 关联的所有 Source 列表。"""
    topic = await db.get(Topic, topic_id)
    if topic is None:
        raise HTTPException(status_code=404, detail="Topic not found")

    stmt = (
        select(Source)
        .select_from(TopicDocument)
        .join(Document, TopicDocument.document_id == Document.id)
        .join(Source, Document.source_id == Source.id)
        .where(TopicDocument.topic_id == topic_id)
        .distinct()
        .order_by(Source.created_at.desc())
    )
    result = await db.execute(stmt)
    sources = result.scalars().all()

    return [
        TopicSourceItem(
            id=s.id,
            url=s.url,
            title=s.title,
            status=s.status.value if s.status else "new",
            created_at=s.created_at,
        )
        for s in sources
    ]


@router.post("/{topic_id}/remove-sources", status_code=204)
async def remove_topic_sources(
    topic_id: str,
    body: TopicRemoveSourcesRequest,
    db: AsyncSession = Depends(get_db),
):
    """批量从 Topic 移除 Source 关联（通过解除 topic_documents 关联）。"""
    topic = await db.get(Topic, topic_id)
    if topic is None:
        raise HTTPException(status_code=404, detail="Topic not found")

    # 找到属于这些 source_ids 的 document_ids
    doc_stmt = select(Document.id).where(Document.source_id.in_(body.source_ids))
    doc_result = await db.execute(doc_stmt)
    doc_ids = [row[0] for row in doc_result.fetchall()]

    if doc_ids:
        from sqlalchemy import delete as sa_delete

        await db.execute(
            sa_delete(TopicDocument).where(
                TopicDocument.topic_id == topic_id,
                TopicDocument.document_id.in_(doc_ids),
            )
        )
        await db.commit()


@router.post("/{topic_id}/move-sources", status_code=204)
async def move_topic_sources(
    topic_id: str,
    body: TopicMoveSourcesRequest,
    db: AsyncSession = Depends(get_db),
):
    """批量将 Source 从当前 Topic 迁移到另一个 Topic。"""
    if topic_id == body.target_topic_id:
        raise HTTPException(status_code=422, detail="不能迁移到自身")

    topic = await db.get(Topic, topic_id)
    if topic is None:
        raise HTTPException(status_code=404, detail="Source topic not found")

    target = await db.get(Topic, body.target_topic_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Target topic not found")

    # 找到属于这些 source_ids 的 document_ids
    doc_stmt = select(Document.id).where(Document.source_id.in_(body.source_ids))
    doc_result = await db.execute(doc_stmt)
    doc_ids = [row[0] for row in doc_result.fetchall()]

    if not doc_ids:
        return

    from sqlalchemy import delete as sa_delete

    # 获取目标 Topic 中已有的 document 关联
    existing_stmt = select(TopicDocument.document_id).where(
        TopicDocument.topic_id == body.target_topic_id,
        TopicDocument.document_id.in_(doc_ids),
    )
    existing_result = await db.execute(existing_stmt)
    existing_doc_ids = set(existing_result.scalars().all())

    # 从源 Topic 解除这些 document_ids
    await db.execute(
        sa_delete(TopicDocument).where(
            TopicDocument.topic_id == topic_id,
            TopicDocument.document_id.in_(doc_ids),
        )
    )

    # 添加到目标 Topic（跳过已存在的）
    for did in doc_ids:
        if did not in existing_doc_ids:
            db.add(TopicDocument(topic_id=body.target_topic_id, document_id=did))

    await db.commit()


@router.delete("/{topic_id}", status_code=204)
async def delete_topic(
    topic_id: str,
    db: AsyncSession = Depends(get_db),
):
    """删除 Topic（仅限 candidate 状态）。"""
    topic = await db.get(Topic, topic_id)
    if topic is None:
        raise HTTPException(status_code=404, detail="Topic not found")

    if topic.status != TopicStatus.CANDIDATE:
        raise HTTPException(
            status_code=422,
            detail="不能删除已接受的 Topic，请先忽略（将 status 改为 ignored）",
        )

    # 删除关联
    from sqlalchemy import delete as sa_delete

    await db.execute(
        sa_delete(TopicDocument).where(TopicDocument.topic_id == topic_id)
    )
    await db.delete(topic)
    await db.commit()
