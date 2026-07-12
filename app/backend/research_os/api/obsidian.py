"""Obsidian 同步 API —— Markdown 导出到本地 Obsidian Vault。"""

import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.api.schemas import ObsidianSyncResponse
from research_os.models.base import get_db
from research_os.models.wiki_page import WikiPage
from research_os.services.obsidian_sync import sync_all_to_obsidian, sync_page_to_obsidian

logger = logging.getLogger(__name__)

router = APIRouter(tags=["obsidian"])


@router.post("/obsidian/sync", response_model=ObsidianSyncResponse)
async def sync_all(
    db: AsyncSession = Depends(get_db),
):
    """全量同步所有 WikiPage 到 Obsidian Vault。"""
    try:
        result = await sync_all_to_obsidian(db)
        await db.commit()
        return ObsidianSyncResponse(
            synced=result["synced"],
            deleted=result["deleted"],
            message=f"已同步 {result['synced']} 个页面，删除 {result['deleted']} 个冗余文件",
        )
    except Exception as exc:
        logger.error("Obsidian full sync failed: %s", exc)
        raise HTTPException(500, f"同步失败: {exc}")


@router.post("/obsidian/sync/{page_id}", response_model=ObsidianSyncResponse)
async def sync_page(
    page_id: str,
    db: AsyncSession = Depends(get_db),
):
    """同步单个 WikiPage 到 Obsidian Vault。"""
    page = await db.get(WikiPage, page_id)
    if not page:
        raise HTTPException(404, "WikiPage 不存在")

    try:
        # 构建 page_id → title 映射以正确渲染 related_pages 双链
        stmt = select(WikiPage.id, WikiPage.title)
        result = await db.execute(stmt)
        page_title_map: dict[str, str] = {row[0]: row[1] for row in result.all()}

        file_path = await sync_page_to_obsidian(page, page_title_map)

        from datetime import datetime, timezone
        page.last_synced_at = datetime.now(timezone.utc)
        await db.commit()

        return ObsidianSyncResponse(
            synced=1,
            deleted=0,
            message=f"已同步到 {file_path}",
        )
    except Exception as exc:
        logger.error("Obsidian sync for page %s failed: %s", page_id, exc)
        raise HTTPException(500, f"同步失败: {exc}")
