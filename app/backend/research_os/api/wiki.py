"""Wiki API —— WikiPage CRUD + WikiPatch 审核 + Patch 生成。"""

import logging
import re
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, func as sa_func
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.api.schemas import (
    WikiPageCreate,
    WikiPageDetailResponse,
    WikiPageResponse,
    WikiPageUpdate,
    WikiPatchAcceptResponse,
    WikiPatchResponse,
)
from research_os.models.base import get_db
from research_os.models.knowledge_note import KnowledgeNote, NoteStatus
from research_os.models.study_session import StudySession
from research_os.models.wiki_page import WikiPage
from research_os.models.wiki_patch import PatchOperation, PatchStatus, WikiPatch
from research_os.services.wiki import generate_patch_for_page

logger = logging.getLogger(__name__)

router = APIRouter(tags=["wiki"])

# 类别列表
VALID_CATEGORIES = ["Concepts", "Topics", "People", "Papers", "Tools", "Projects", "Sources"]


# ---- Slug 生成帮助函数 ----


def _generate_slug(title: str, existing_slugs: set[str]) -> str:
    """从标题生成唯一的 URL slug。"""
    slug = title.lower().strip()
    slug = re.sub(r'[^\w\s-]', '', slug)
    slug = re.sub(r'[\s_]+', '-', slug)
    slug = re.sub(r'-+', '-', slug)
    slug = slug.strip('-')

    if not slug:
        slug = "untitled"

    base_slug = slug
    counter = 1
    while slug in existing_slugs:
        slug = f"{base_slug}-{counter}"
        counter += 1
    return slug


# ---- WikiPage CRUD ----


@router.post("/wiki/pages", response_model=WikiPageResponse, status_code=201)
async def create_wiki_page(
    body: WikiPageCreate,
    db: AsyncSession = Depends(get_db),
):
    """创建 WikiPage。"""
    # 获取已有 slugs 用于去重
    result = await db.execute(select(WikiPage.slug))
    existing_slugs = set(row[0] for row in result.all())

    slug = _generate_slug(body.title, existing_slugs)

    page = WikiPage(
        title=body.title,
        slug=slug,
        category=body.category or "Concepts",
        aliases=body.aliases or [],
        summary=body.summary,
        body=body.body,
        related_pages=body.related_pages or [],
        source_refs=body.source_refs or [],
        knowledge_note_ids=body.knowledge_note_ids or [],
    )
    db.add(page)
    await db.commit()
    await db.refresh(page)

    return _to_wiki_response(page)


@router.get("/wiki/pages", response_model=list[WikiPageResponse])
async def list_wiki_pages(
    category: Optional[str] = None,
    search: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    """列出 WikiPage（支持 category 过滤和 search 搜索）。"""
    stmt = select(WikiPage)

    if category:
        stmt = stmt.where(WikiPage.category == category)
    if search:
        like_pattern = f"%{search}%"
        stmt = stmt.where(
            (WikiPage.title.ilike(like_pattern)) | (WikiPage.summary.ilike(like_pattern))
        )

    stmt = stmt.order_by(WikiPage.updated_at.desc())
    result = await db.execute(stmt)
    pages = result.scalars().all()

    return [_to_wiki_response(p) for p in pages]


@router.get("/wiki/pages/{page_id}", response_model=WikiPageDetailResponse)
async def get_wiki_page(
    page_id: str,
    db: AsyncSession = Depends(get_db),
):
    """获取 WikiPage 详情（含关联 Note、Session、反向链接）。"""
    page = await db.get(WikiPage, page_id)
    if not page:
        raise HTTPException(404, "WikiPage 不存在")

    resp = _to_wiki_response(page)

    # 关联的 Knowledge Notes
    related_notes: list = []
    note_ids = page.knowledge_note_ids or []
    if note_ids:
        note_stmt = select(KnowledgeNote).where(KnowledgeNote.id.in_(note_ids))
        note_result = await db.execute(note_stmt)
        related_notes = list(note_result.scalars().all())

    # 反向链接（哪些其他页面引用了此页面）
    pages_stmt = select(WikiPage).where(WikiPage.id != page_id)
    pages_result = await db.execute(pages_stmt)
    all_pages = pages_result.scalars().all()
    backlinks = []
    for other in all_pages:
        rp = other.related_pages or []
        if page_id in rp:
            backlinks.append({
                "id": other.id,
                "title": other.title,
                "slug": other.slug,
            })

    # 关联的 Study Sessions（通过 knowledge_note_ids）
    related_sessions: list = []
    if note_ids:
        notes_for_session = (
            select(KnowledgeNote.study_session_id)
            .where(KnowledgeNote.id.in_(note_ids))
            .distinct()
        )
        session_ids_result = await db.execute(notes_for_session)
        session_ids = [row[0] for row in session_ids_result.all()]
        if session_ids:
            session_stmt = select(StudySession).where(StudySession.id.in_(session_ids))
            session_result = await db.execute(session_stmt)
            related_sessions = list(session_result.scalars().all())

    return WikiPageDetailResponse(
        **resp.model_dump(),
        related_notes=related_notes,
        related_sessions=[
            {"id": s.id, "name": s.name, "status": s.status.value if hasattr(s.status, 'value') else str(s.status)}
            for s in related_sessions
        ],
        backlinks=backlinks,
    )


@router.patch("/wiki/pages/{page_id}", response_model=WikiPageResponse)
async def update_wiki_page(
    page_id: str,
    body: WikiPageUpdate,
    db: AsyncSession = Depends(get_db),
):
    """更新 WikiPage。"""
    page = await db.get(WikiPage, page_id)
    if not page:
        raise HTTPException(404, "WikiPage 不存在")

    update_data = body.model_dump(exclude_unset=True)

    # 如果更新了 title，重新生成 slug
    if "title" in update_data and update_data["title"] and update_data["title"] != page.title:
        result = await db.execute(select(WikiPage.slug))
        existing_slugs = set(row[0] for row in result.all())
        existing_slugs.discard(page.slug)
        page.slug = _generate_slug(update_data["title"], existing_slugs)
        page.title = update_data["title"]

    if "category" in update_data:
        page.category = update_data["category"]
    if "aliases" in update_data:
        page.aliases = update_data["aliases"]
    if "summary" in update_data:
        page.summary = update_data["summary"]
    if "body" in update_data:
        page.body = update_data["body"]
    if "related_pages" in update_data:
        page.related_pages = update_data["related_pages"]
    if "source_refs" in update_data:
        page.source_refs = update_data["source_refs"]
    if "knowledge_note_ids" in update_data:
        page.knowledge_note_ids = update_data["knowledge_note_ids"]

    # 标记需要重新同步
    page.last_synced_at = None

    await db.commit()
    await db.refresh(page)

    return _to_wiki_response(page)


@router.delete("/wiki/pages/{page_id}", status_code=204)
async def delete_wiki_page(
    page_id: str,
    db: AsyncSession = Depends(get_db),
):
    """删除 WikiPage。"""
    page = await db.get(WikiPage, page_id)
    if not page:
        raise HTTPException(404, "WikiPage 不存在")

    # 从其他页面的 related_pages 中移除此引用
    all_pages_stmt = select(WikiPage).where(WikiPage.id != page_id)
    all_result = await db.execute(all_pages_stmt)
    all_pages = all_result.scalars().all()
    for other in all_pages:
        rp = list(other.related_pages or [])
        if page_id in rp:
            rp.remove(page_id)
            other.related_pages = rp  # 重新赋值以触发 ORM change detection

    await db.delete(page)
    await db.commit()


# ---- Wiki Patch 审核 ----


@router.get("/wiki/patches", response_model=list[WikiPatchResponse])
async def list_patches(
    status: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    """列出 Wiki Patch（支持 status 过滤）。"""
    stmt = select(WikiPatch)
    if status:
        try:
            PatchStatus(status)
            stmt = stmt.where(WikiPatch.status == status)
        except ValueError:
            raise HTTPException(422, f"无效的状态: {status}")

    stmt = stmt.order_by(WikiPatch.created_at.asc())
    result = await db.execute(stmt)
    patches = result.scalars().all()

    # 加载 source_session_name
    responses = []
    session_cache: dict[str, str] = {}
    for patch in patches:
        session_name = None
        if patch.source_session_id:
            if patch.source_session_id in session_cache:
                session_name = session_cache[patch.source_session_id]
            else:
                session = await db.get(StudySession, patch.source_session_id)
                if session:
                    session_name = session.name
                    session_cache[patch.source_session_id] = session.name
        responses.append(_to_patch_response(patch, session_name))
    return responses


@router.get("/wiki/patches/{patch_id}", response_model=WikiPatchResponse)
async def get_patch(
    patch_id: str,
    db: AsyncSession = Depends(get_db),
):
    """获取 Wiki Patch 详情。"""
    patch = await db.get(WikiPatch, patch_id)
    if not patch:
        raise HTTPException(404, "WikiPatch 不存在")

    session_name = None
    if patch.source_session_id:
        session = await db.get(StudySession, patch.source_session_id)
        if session:
            session_name = session.name

    return _to_patch_response(patch, session_name)


@router.post("/wiki/patches/{patch_id}/accept", response_model=WikiPatchAcceptResponse)
async def accept_patch(
    patch_id: str,
    db: AsyncSession = Depends(get_db),
):
    """接受 Wiki Patch（执行变更）。"""
    patch = await db.get(WikiPatch, patch_id)
    if not patch:
        raise HTTPException(404, "WikiPatch 不存在")
    if patch.status != PatchStatus.PENDING:
        raise HTTPException(422, "Patch 已处理")

    now = datetime.now(timezone.utc)
    page_id: Optional[str] = None
    message: str = ""

    if patch.operation == PatchOperation.CREATE:
        # 创建新 WikiPage
        proposed = patch.proposed_changes or {}
        title = patch.target_page_title or proposed.get("title", "Untitled")

        result = await db.execute(select(WikiPage.slug))
        existing_slugs = set(row[0] for row in result.all())
        slug = _generate_slug(title, existing_slugs)

        page = WikiPage(
            title=title,
            slug=slug,
            category=proposed.get("category", "Concepts"),
            summary=proposed.get("summary"),
            body=proposed.get("body"),
            aliases=proposed.get("aliases", []),
            related_pages=proposed.get("related_pages", []),
            source_refs=patch.evidence_refs or [],
            knowledge_note_ids=[
                ref.get("knowledge_note_id")
                for ref in (patch.evidence_refs or [])
                if ref.get("knowledge_note_id")
            ],
        )
        db.add(page)
        await db.flush()
        page_id = page.id
        message = f"已创建 WikiPage「{title}」"

    elif patch.operation == PatchOperation.UPDATE:
        # 更新已有 WikiPage
        if not patch.target_page_id:
            raise HTTPException(422, "update 操作缺少 target_page_id")

        page = await db.get(WikiPage, patch.target_page_id)
        if not page:
            raise HTTPException(422, f"目标 WikiPage {patch.target_page_id} 不存在")

        proposed = patch.proposed_changes or {}
        if "summary" in proposed:
            page.summary = proposed["summary"]
        if "body" in proposed:
            page.body = proposed["body"]
        if "aliases" in proposed:
            page.aliases = proposed["aliases"]
        if "related_pages" in proposed:
            page.related_pages = proposed["related_pages"]

        # 合并 evidence_refs
        existing_refs = page.source_refs or []
        new_refs = patch.evidence_refs or []
        seen = {str(r) for r in existing_refs}
        for ref in new_refs:
            if str(ref) not in seen:
                existing_refs.append(ref)
                seen.add(str(ref))
        page.source_refs = existing_refs

        # 合并 knowledge_note_ids
        existing_ids = set(page.knowledge_note_ids or [])
        for ref in (patch.evidence_refs or []):
            note_id = ref.get("knowledge_note_id")
            if note_id:
                existing_ids.add(note_id)
        page.knowledge_note_ids = list(existing_ids)

        page.last_synced_at = None
        page_id = page.id
        message = f"已更新 WikiPage「{page.title}」"

    elif patch.operation == PatchOperation.LINK:
        proposed = patch.proposed_changes or {}
        from_id = proposed.get("from_page_id") or patch.target_page_id
        to_id = proposed.get("to_page_id")

        if not from_id or not to_id:
            raise HTTPException(422, "link 操作需要 from_page_id 和 to_page_id")

        from_page = await db.get(WikiPage, from_id)
        to_page = await db.get(WikiPage, to_id)
        if not from_page or not to_page:
            raise HTTPException(422, "链接目标页面不存在")

        # 双向添加 related_pages
        from_rp = list(from_page.related_pages or [])
        if to_id not in from_rp:
            from_rp.append(to_id)
            from_page.related_pages = from_rp

        to_rp = list(to_page.related_pages or [])
        if from_id not in to_rp:
            to_rp.append(from_id)
            to_page.related_pages = to_rp

        page_id = from_id
        message = f"已建立「{from_page.title}」↔「{to_page.title}」的双链"

    # 更新 Patch 状态
    patch.status = PatchStatus.ACCEPTED
    patch.reviewed_at = now

    await db.commit()

    return WikiPatchAcceptResponse(
        patch_id=patch.id,
        operation=patch.operation.value,
        page_id=page_id,
        message=message,
    )


@router.post("/wiki/patches/{patch_id}/reject")
async def reject_patch(
    patch_id: str,
    db: AsyncSession = Depends(get_db),
):
    """拒绝 Wiki Patch。"""
    patch = await db.get(WikiPatch, patch_id)
    if not patch:
        raise HTTPException(404, "WikiPatch 不存在")
    if patch.status != PatchStatus.PENDING:
        raise HTTPException(422, "Patch 已处理")

    patch.status = PatchStatus.REJECTED
    patch.reviewed_at = datetime.now(timezone.utc)
    await db.commit()

    return {"message": "Patch 已拒绝", "patch_id": patch.id}


# ---- Wiki Patch 生成 ----


@router.post("/wiki/pages/{page_id}/generate-patch")
async def generate_patch(
    page_id: str,
    db: AsyncSession = Depends(get_db),
):
    """为单个 WikiPage 生成更新建议。"""
    page = await db.get(WikiPage, page_id)
    if not page:
        raise HTTPException(404, "WikiPage 不存在")

    try:
        patches = await generate_patch_for_page(db, page)
    except Exception as exc:
        raise HTTPException(500, f"Patch 生成失败: {exc}")

    await db.commit()

    if not patches:
        return {"message": "No new updates to propose", "patches": []}

    session_name = None
    return {
        "message": f"生成了 {len(patches)} 个 Patch",
        "patches": [_to_patch_response(p, None) for p in patches],
    }


# ---- Helpers ----


def _to_wiki_response(page: WikiPage) -> WikiPageResponse:
    """将 WikiPage 模型转为响应 schema。"""
    note_count = len(page.knowledge_note_ids) if page.knowledge_note_ids else 0
    return WikiPageResponse(
        id=page.id,
        title=page.title,
        slug=page.slug,
        category=page.category,
        aliases=page.aliases,
        summary=page.summary,
        body=page.body,
        related_pages=page.related_pages,
        source_refs=page.source_refs,
        knowledge_note_ids=page.knowledge_note_ids,
        obsidian_path=page.obsidian_path,
        last_synced_at=page.last_synced_at,
        related_note_count=note_count,
        created_at=page.created_at,
        updated_at=page.updated_at,
    )


def _to_patch_response(patch: WikiPatch, source_session_name: Optional[str] = None) -> WikiPatchResponse:
    """将 WikiPatch 模型转为响应 schema。"""
    return WikiPatchResponse(
        id=patch.id,
        target_page_id=patch.target_page_id,
        target_page_title=patch.target_page_title,
        operation=patch.operation.value if isinstance(patch.operation, PatchOperation) else str(patch.operation),
        proposed_changes=patch.proposed_changes,
        evidence_refs=patch.evidence_refs,
        confidence=patch.confidence,
        source_session_id=patch.source_session_id,
        source_session_name=source_session_name,
        status=patch.status.value if isinstance(patch.status, PatchStatus) else str(patch.status),
        reviewed_at=patch.reviewed_at,
        created_at=patch.created_at,
        updated_at=patch.updated_at,
    )
