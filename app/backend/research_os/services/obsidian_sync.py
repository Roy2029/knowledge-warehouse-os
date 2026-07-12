"""Obsidian 同步服务 —— Markdown 渲染与 Vault 文件管理。"""

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.config import settings
from research_os.models.wiki_page import WikiPage

logger = logging.getLogger(__name__)

# 类别 → Obsidian 子目录映射
CATEGORY_DIRS: dict[str, str] = {
    "Concepts": "10_Concepts",
    "Topics": "20_Topics",
    "People": "30_People",
    "Papers": "40_Papers",
    "Tools": "50_Tools",
    "Projects": "60_Projects",
    "Sources": "90_Sources",
}

DEFAULT_CATEGORY = "Concepts"

# 受管子目录前缀（所有这些目录下的文件由系统管理）
MANAGED_DIRS = set(CATEGORY_DIRS.values())

# manifest 文件名
MANIFEST_FILENAME = ".wikisync_manifest.json"


def _get_vault_dir() -> Path:
    """获取 Obsidian Vault 目录（确保存在）。"""
    vault_dir = Path(settings.obsidian_vault_dir)
    if not vault_dir.is_absolute():
        vault_dir = Path(settings.project_root) / vault_dir
    vault_dir.mkdir(parents=True, exist_ok=True)
    return vault_dir


def _get_category_dir(category: str) -> str:
    """将类别映射到 Obsidian 子目录名。"""
    return CATEGORY_DIRS.get(category, f"10_{category}")


def _load_manifest(vault_dir: Path) -> set[str]:
    """加载同步文件清单。返回已同步文件的绝对路径集合。"""
    manifest_path = vault_dir / MANIFEST_FILENAME
    if not manifest_path.exists():
        return set()
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        return set(data.get("synced_files", []))
    except (json.JSONDecodeError, KeyError) as exc:
        logger.warning("Failed to parse manifest, treating as empty: %s", exc)
        return set()


def _save_manifest(vault_dir: Path, synced_paths: set[str]) -> None:
    """保存同步文件清单。"""
    manifest_path = vault_dir / MANIFEST_FILENAME
    manifest_path.write_text(
        json.dumps({
            "synced_files": sorted(synced_paths),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _is_in_managed_dir(file_path: str, vault_dir: Path) -> bool:
    """检查文件是否在受管目录下。"""
    try:
        rel = Path(file_path).relative_to(vault_dir)
        # 取第一级目录
        parts = rel.parts
        if parts and parts[0] in MANAGED_DIRS:
            return True
        return False
    except ValueError:
        return False


def render_wiki_page_markdown(page: WikiPage, page_title_map: dict[str, str] | None = None) -> str:
    """将 WikiPage 渲染为 Obsidian 兼容的 Markdown 字符串。

    Args:
        page: WikiPage 模型实例。
        page_title_map: page_id → title 的映射，用于解析 related_pages 中的 ID 为实际标题。
    """
    lines: list[str] = []

    # Frontmatter
    aliases = page.aliases or []
    aliases_yaml = ", ".join(f'"{a}"' for a in aliases)
    created = page.created_at.isoformat() if page.created_at else ""
    updated = page.updated_at.isoformat() if page.updated_at else ""

    lines.append("---")
    lines.append(f"title: \"{page.title}\"")
    lines.append(f"aliases: [{aliases_yaml}]")
    lines.append(f"category: {page.category}")
    lines.append(f"created: {created}")
    lines.append(f"updated: {updated}")
    lines.append(f"tags: [wiki, {page.category.lower()}]")
    lines.append("---")
    lines.append("")

    # 标题
    lines.append(f"# {page.title}")
    lines.append("")

    # Definition
    if page.summary:
        lines.append("## Definition")
        lines.append("")
        lines.append(page.summary)
        lines.append("")

    # Key Ideas (从 body 中提取或留给 body)
    # Body 内容（直接渲染）
    if page.body:
        lines.append(page.body)
        lines.append("")

    # Related Concepts
    related_pages = page.related_pages or []
    if related_pages:
        lines.append("## Related Concepts")
        lines.append("")
        title_map = page_title_map or {}
        for rp_ref in related_pages:
            # rp_ref 是 page_id；用 title_map 解析为标题，fallback 到 ID 自身
            display_name = title_map.get(rp_ref, rp_ref)
            lines.append(f"- [[{display_name}]]")
        lines.append("")

    # Evidence / Source References
    source_refs = page.source_refs or []
    if source_refs:
        lines.append("## Source References")
        lines.append("")
        for ref in source_refs:
            ref_title = ref.get("title", ref.get("source_title", "Untitled"))
            ref_id = ref.get("document_id", ref.get("source_id", ""))
            lines.append(f"- [{ref_title}] (ID: {ref_id})")
        lines.append("")

    # Open Questions
    lines.append("## Open Questions")
    lines.append("")
    lines.append("<!-- 待补充 -->")
    lines.append("")

    # Update Log
    lines.append("## Update Log")
    lines.append("")
    lines.append(f"- {updated} — Knowledge Notes 更新")
    lines.append("")

    return "\n".join(lines)


def _get_obsidian_path(page: WikiPage) -> str:
    """计算 WikiPage 在 Obsidian Vault 中的相对路径。"""
    category_dir = _get_category_dir(page.category)
    filename = f"{page.slug}.md"
    return f"{category_dir}/{filename}"


async def sync_page_to_obsidian(page: WikiPage, page_title_map: dict[str, str] | None = None) -> str:
    """同步单个 WikiPage 到 Obsidian Vault。返回写入的文件绝对路径。"""
    vault_dir = _get_vault_dir()
    rel_path = _get_obsidian_path(page)
    file_path = vault_dir / rel_path

    # 确保子目录存在
    file_path.parent.mkdir(parents=True, exist_ok=True)

    # 渲染 Markdown（传入标题映射以正确解析 related_pages 链接）
    markdown = render_wiki_page_markdown(page, page_title_map)

    # 写入文件
    file_path.write_text(markdown, encoding="utf-8")
    logger.info("Synced WikiPage '%s' to %s", page.title, file_path)

    return str(file_path)


async def sync_all_to_obsidian(db: AsyncSession) -> dict:
    """全量同步所有 WikiPage 到 Obsidian Vault。

    使用 manifest 文件追踪受管文件，仅清理 manifest 中记录但不再属于当前同步集合的
    陈旧文件。Vault 根目录和不受管子目录下的用户手动笔记不会被删除。

    返回 {"synced": N, "deleted": M}
    """
    vault_dir = _get_vault_dir()

    # 获取所有 WikiPage
    stmt = select(WikiPage).order_by(WikiPage.updated_at.desc())
    result = await db.execute(stmt)
    pages = result.scalars().all()

    # 构建 page_id → title 映射，用于 related_pages 链接解析
    page_title_map: dict[str, str] = {p.id: p.title for p in pages}

    synced = 0
    synced_paths: set[str] = set()
    now = datetime.now(timezone.utc)

    for page in pages:
        try:
            file_path = await sync_page_to_obsidian(page, page_title_map)
            synced_paths.add(file_path)

            # 更新同步时间
            page.last_synced_at = now
            rel_path = _get_obsidian_path(page)
            page.obsidian_path = rel_path

            synced += 1
        except Exception as exc:
            logger.error("Failed to sync WikiPage '%s': %s", page.title, exc)

    await db.flush()

    # 基于 manifest 清理陈旧文件（仅限受管目录下的文件）
    previous_manifest = _load_manifest(vault_dir)
    deleted = 0
    for old_path_str in previous_manifest:
        if old_path_str not in synced_paths:
            old_path = Path(old_path_str)
            if _is_in_managed_dir(old_path_str, vault_dir) and old_path.exists():
                try:
                    old_path.unlink()
                    deleted += 1
                    logger.info("Removed orphaned Obsidian file: %s", old_path_str)
                except OSError as exc:
                    logger.warning("Failed to remove orphaned file %s: %s", old_path_str, exc)

    # 清理受管目录下的空目录
    for cat_dir_name in MANAGED_DIRS:
        cat_dir = vault_dir / cat_dir_name
        if cat_dir.exists() and cat_dir.is_dir():
            try:
                # 如果目录下没有 .md 文件了，删除空目录
                if not any(cat_dir.iterdir()):
                    cat_dir.rmdir()
            except OSError:
                pass  # 目录非空或其他错误，忽略

    # 更新 manifest
    _save_manifest(vault_dir, synced_paths)

    return {"synced": synced, "deleted": deleted}
