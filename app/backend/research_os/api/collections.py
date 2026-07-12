"""Collection API 路由。"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.api.schemas import (
    ClusterRequest,
    ClusterResponse,
    CollectionCreate,
    CollectionResponse,
    CollectionUpdate,
    TopicResponse,
)
from research_os.models import Collection, Source, Topic
from research_os.models.base import get_db
from research_os.services.topic_clustering import run_clustering

router = APIRouter(prefix="/collections", tags=["collections"])


@router.post("", response_model=CollectionResponse, status_code=201)
async def create_collection(
    body: CollectionCreate,
    db: AsyncSession = Depends(get_db),
):
    c = Collection(
        name=body.name,
        platform=body.platform,
        external_id=body.external_id,
        description=body.description,
        parent_id=body.parent_id,
    )
    db.add(c)
    await db.commit()
    await db.refresh(c)
    return _to_response(c, 0)


@router.get("", response_model=list[CollectionResponse])
async def list_collections(db: AsyncSession = Depends(get_db)):
    stmt = select(Collection).order_by(Collection.created_at.desc())
    result = await db.execute(stmt)
    collections = result.scalars().all()

    responses = []
    for c in collections:
        count_stmt = select(func.count(Source.id)).where(Source.collection_id == c.id)
        count_result = await db.execute(count_stmt)
        count = count_result.scalar() or 0
        responses.append(_to_response(c, count))
    return responses


@router.get("/{collection_id}", response_model=CollectionResponse)
async def get_collection(
    collection_id: str,
    db: AsyncSession = Depends(get_db),
):
    c = await db.get(Collection, collection_id)
    if c is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Collection not found")

    count_stmt = select(func.count(Source.id)).where(Source.collection_id == c.id)
    count_result = await db.execute(count_stmt)
    count = count_result.scalar() or 0
    return _to_response(c, count)


@router.patch("/{collection_id}", response_model=CollectionResponse)
async def update_collection(
    collection_id: str,
    body: CollectionUpdate,
    db: AsyncSession = Depends(get_db),
):
    """更新 Collection 的 name 和 description。"""
    c = await db.get(Collection, collection_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Collection not found")

    if body.name is not None:
        c.name = body.name
    if body.description is not None:
        c.description = body.description

    await db.commit()
    await db.refresh(c)

    count_stmt = select(func.count(Source.id)).where(Source.collection_id == c.id)
    count_result = await db.execute(count_stmt)
    count = count_result.scalar() or 0
    return _to_response(c, count)


@router.delete("/{collection_id}", status_code=204)
async def delete_collection(
    collection_id: str,
    db: AsyncSession = Depends(get_db),
):
    """删除 Collection：解除所有关联（Source 的 collection_id 置空、Topic 的 collection 关联置空）。"""
    c = await db.get(Collection, collection_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Collection not found")

    # 1. 解除所有 Source 的 collection_id
    update_sources_stmt = (
        Source.__table__.update()
        .where(Source.collection_id == collection_id)
        .values(collection_id=None)
    )
    await db.execute(update_sources_stmt)

    # 2. 解除所有 Topic 的 collection_id
    update_topics_stmt = (
        Topic.__table__.update()
        .where(Topic.collection_id == collection_id)
        .values(collection_id=None)
    )
    await db.execute(update_topics_stmt)

    # 3. 删除 Collection
    await db.delete(c)
    await db.commit()


def _to_response(c: Collection, source_count: int) -> CollectionResponse:
    return CollectionResponse(
        id=c.id,
        name=c.name,
        platform=c.platform,
        description=c.description,
        parent_id=c.parent_id,
        source_count=source_count,
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


# ---------- 聚类触发 ----------


@router.post(
    "/{collection_id}/cluster",
    response_model=ClusterResponse,
)
async def trigger_clustering(
    collection_id: str,
    body: ClusterRequest = ClusterRequest(),
    db: AsyncSession = Depends(get_db),
):
    """触发聚类：对 Collection 内已索引文档进行语义聚类，生成 Topic 候选。"""
    col = await db.get(Collection, collection_id)
    if col is None:
        raise HTTPException(status_code=404, detail="Collection not found")

    try:
        result = await run_clustering(
            db,
            collection_id=collection_id,
            algorithm=body.algorithm,
            n_clusters=body.n_clusters,
            min_cluster_size=body.min_cluster_size,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    topic_responses = []
    for t in result["topics"]:
        topic_responses.append(
            TopicResponse(
                id=t["id"],
                collection_id=collection_id,
                name=t["name"],
                status="candidate",
                document_count=t["document_count"],
            )
        )

    return ClusterResponse(topics=topic_responses, noise_count=result["noise_count"])
