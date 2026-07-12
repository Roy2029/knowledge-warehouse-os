"""Document 和 Asset API 路由。"""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.api.schemas import ChunkResponse, DocumentDetailResponse, DocumentResponse
from research_os.models.asset import Asset
from research_os.models.base import get_db
from research_os.models.chunk import Chunk
from research_os.models.document import Document

router = APIRouter(tags=["documents"])


@router.get("/documents/{document_id}", response_model=DocumentDetailResponse)
async def get_document(
    document_id: str,
    db: AsyncSession = Depends(get_db),
):
    doc = await db.get(Document, document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return DocumentDetailResponse.model_validate(doc)


@router.get("/documents/{document_id}/chunks", response_model=list[ChunkResponse])
async def get_document_chunks(
    document_id: str,
    db: AsyncSession = Depends(get_db),
):
    """返回 Document 的所有 Chunk（按 chunk_index 排序，不含 embedding）。"""
    doc = await db.get(Document, document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")

    stmt = (
        select(Chunk)
        .where(Chunk.document_id == document_id)
        .order_by(Chunk.chunk_index)
    )
    result = await db.execute(stmt)
    chunks = result.scalars().all()
    return [ChunkResponse.model_validate(c) for c in chunks]


@router.get("/assets/{asset_id}")
async def get_asset(
    asset_id: str,
    db: AsyncSession = Depends(get_db),
):
    """返回 Asset 文件内容或文件下载。"""
    asset = await db.get(Asset, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found")

    from pathlib import Path

    file_path = Path(asset.storage_uri)
    if not file_path.exists():
        # 尝试相对于 data_dir
        from research_os.config import settings

        file_path = settings.data_dir / asset.storage_uri

    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Asset file not found on disk")

    media_type = asset.mime_type or "application/octet-stream"
    return FileResponse(str(file_path), media_type=media_type)
