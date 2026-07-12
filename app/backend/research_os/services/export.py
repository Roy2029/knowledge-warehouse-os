"""Source 导出服务 —— 将 Source 的 Document 和 Asset 导出为本地 Markdown 文件。"""

import logging
import re
from pathlib import Path
from typing import Any, Optional

import aiofiles
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from research_os.config import settings
from research_os.models.document import Document, DocumentType
from research_os.models.source import Source

logger = logging.getLogger(__name__)

# Windows/macOS/Linux 文件名非法字符
_ILLEGAL_CHARS = re.compile(r'[<>:"/\\|?*]')


def sanitize_filename(name: str, max_len: int = 200) -> str:
    """清理文件名，替换非法字符，限长。

    保留中英文、数字、空格、常用标点。非法字符替换为下划线。
    去除首尾空格和点号（Windows 限制）。
    """
    if not name:
        return "未命名"
    cleaned = _ILLEGAL_CHARS.sub("_", name)
    cleaned = cleaned.strip().rstrip(".")
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip(".")
    return cleaned or "未命名"


def _build_yaml_frontmatter(source: Source, document: Document) -> str:
    """为转写类文档生成 YAML frontmatter，包含标题、来源链接等元信息。"""
    fields: dict[str, Any] = {
        "title": source.title or document.title or "未命名",
        "source": source.url or "",
        "type": document.document_type.value if document.document_type else "transcript",
    }

    # 可选字段：有值时才写入
    if source.bvid:
        fields["bvid"] = source.bvid
    if source.author:
        fields["author"] = source.author
    if source.platform:
        fields["platform"] = source.platform
    if document.parser:
        fields["parser"] = document.parser
    if document.language:
        fields["language"] = document.language
    if document.created_at:
        fields["date"] = document.created_at.strftime("%Y-%m-%d")

    lines = ["---"]
    for k, v in fields.items():
        if v == "" or v is None:
            lines.append(f"{k}:")
        elif isinstance(v, str) and ("\n" in v or ":" in v):
            # 含特殊字符的值用引号包裹
            escaped = v.replace('"', '\\"')
            lines.append(f'{k}: "{escaped}"')
        else:
            lines.append(f"{k}: {v}")
    lines.append("---")
    return "\n".join(lines)


def render_source_markdown(source: Source, document: Document) -> str:
    """将 Source + Document 渲染为 Markdown 文件供本地导出。

    - 转写类文档（TRANSCRIPT）：自动生成 YAML frontmatter（标题、来源链接等）。
    - 文章类文档（ARTICLE_TEXT）：原文自带的 YAML（如 trafilatura 提取的元信息）完整保留。
    """
    content = document.content or ""

    if not content.strip():
        content = (
            f"# {source.title or '未命名来源'}\n\n"
            f"此来源没有正文内容。\n"
            f"- URL: {source.url or '无'}\n"
        )

    # 为转写类文档附加 YAML frontmatter
    if document.document_type == DocumentType.TRANSCRIPT:
        frontmatter = _build_yaml_frontmatter(source, document)
        # 若原文已自带 YAML frontmatter（不太可能但防御），则不重复添加
        if not content.lstrip().startswith("---"):
            content = f"{frontmatter}\n\n{content}"

    return content


async def export_single_source(
    source_id: str,
    db: AsyncSession,
    target_dir: Optional[Path] = None,
) -> dict:
    """导出单个 Source 的所有 Document 到本地（仅 .md 文件，扁平输出）。

    Args:
        source_id: Source ID
        db: 数据库会话
        target_dir: 目标目录，为 None 时使用 settings.export_dir

    Returns:
        {"exported_documents": N, "target_dir": str, "files": [...], "errors": [...]}
    """
    stmt = (
        select(Source)
        .options(selectinload(Source.documents))
        .where(Source.id == source_id)
    )
    result = await db.execute(stmt)
    source = result.scalar_one_or_none()
    if source is None:
        raise ValueError(f"Source {source_id} 不存在")

    base_dir = target_dir or settings.export_dir.expanduser().resolve()
    base_dir = Path(base_dir).expanduser().resolve()

    return await _write_source_files(source, base_dir)


async def export_batch_sources(
    source_ids: list[str],
    db: AsyncSession,
    collection_name: Optional[str] = None,
    target_dir: Optional[Path] = None,
) -> dict:
    """批量导出多个 Source 到扁平 collection 文件夹。

    所有 .md 文件直接放入 collection 文件夹，不建 per-source 子目录。

    Args:
        source_ids: Source ID 列表
        db: 数据库会话
        collection_name: Collection 名称，提供时在目标目录下创建同名子文件夹
        target_dir: 目标根目录，为 None 时使用 settings.export_dir

    Returns:
        {"exported_sources": N, "exported_documents": M, "target_dir": str, "errors": [...]}
    """
    # 验证所有 Source 存在
    stmt = (
        select(Source)
        .options(selectinload(Source.documents))
        .where(Source.id.in_(source_ids))
    )
    result = await db.execute(stmt)
    sources = list(result.unique().scalars().all())

    found_ids = {s.id for s in sources}
    missing = [sid for sid in source_ids if sid not in found_ids]
    if missing:
        raise ValueError(f"以下 Source ID 不存在: {', '.join(missing[:5])}")

    # 确定根目录
    root = (target_dir or settings.export_dir).expanduser().resolve()
    if collection_name:
        root = root / sanitize_filename(collection_name)

    total_docs = 0
    total_errors: list[str] = []

    for source in sources:
        try:
            result = await _write_source_files(source, root)
            total_docs += result.get("exported_documents", 0)
            total_errors.extend(result.get("errors", []))
        except Exception as exc:
            logger.exception("Failed to export source %s", source.id)
            total_errors.append(f"{source.title or source.id[:12]}: {exc}")

    return {
        "exported_sources": len(sources),
        "exported_documents": total_docs,
        "target_dir": str(root),
        "message": f"已导出 {len(sources)} 个来源（{total_docs} 个文档）到 {root}",
        "errors": total_errors,
    }


async def export_collection_sources(
    collection_id: str,
    db: AsyncSession,
    collection_name: str | None = None,
    target_dir: Path | None = None,
) -> dict:
    """导出 Collection 中的所有 Source。

    自动遍历所有页获取全部 source_ids，不受单页 20 条限制。

    Args:
        collection_id: Collection ID
        db: 数据库会话
        collection_name: Collection 名称，提供时在目标目录下创建同名子文件夹
        target_dir: 目标根目录，为 None 时使用 settings.export_dir

    Returns:
        {"exported_sources": N, "exported_documents": M, "target_dir": str, "errors": [...]}
    """
    # 获取 collection 下所有 Source ID（不分页，只取 ID）
    stmt = (
        select(Source.id)
        .where(Source.collection_id == collection_id)
    )
    result = await db.execute(stmt)
    all_ids = [row[0] for row in result.all()]

    if not all_ids:
        raise ValueError(f"Collection {collection_id} 中没有资料")

    # 复用批量导出逻辑
    return await export_batch_sources(all_ids, db, collection_name, target_dir)


async def _write_source_files(source: Source, base_dir: Path) -> dict:
    """将 Source 的文档直接写入 base_dir（扁平结构，仅 .md 文件，无 assets）。

    文件名使用 source 标题：
    - 单文档：{source_title}.md
    - 多文档：{source_title}_001.md, {source_title}_002.md, ...

    内部函数，被 export_single_source 和 export_batch_sources 共用。
    """
    base_dir.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    files: list[str] = []

    documents = source.documents or []
    source_title = sanitize_filename(source.title or source.id[:12])

    # ---- 导出 Documents ----
    if documents:
        for i, doc in enumerate(documents):
            if len(documents) == 1:
                stem = source_title
            else:
                stem = f"{source_title}_{i + 1:03d}"

            file_path = base_dir / f"{stem}.md"

            # 文件名冲突（来自其他 source）→ 追加后缀
            counter = 2
            original_stem = stem
            while file_path.exists():
                stem = f"{original_stem}_{counter:03d}"
                file_path = base_dir / f"{stem}.md"
                counter += 1

            content = render_source_markdown(source, doc)
            try:
                async with aiofiles.open(file_path, "w", encoding="utf-8") as f:
                    await f.write(content)
                files.append(str(file_path))
            except OSError as exc:
                logger.error("Failed to write document %s: %s", doc.id, exc)
                errors.append(f"写入失败: {file_path.name}: {exc}")
    else:
        # Source 无文档 → 写一个占位 README（使用 source 标题命名）
        readme_path = base_dir / f"{source_title}.md"
        counter = 2
        original_path = readme_path
        while readme_path.exists():
            readme_path = Path(str(original_path.with_stem(f"{source_title}_{counter:03d}")))
            counter += 1
        try:
            async with aiofiles.open(readme_path, "w", encoding="utf-8") as f:
                await f.write(
                    f"# {source.title or '未命名来源'}\n\n"
                    f"此来源没有关联文档。\n"
                    f"- URL: {source.url or '无'}\n"
                    f"- 类型: {source.type.value if source.type else '未知'}\n"
                    f"- 状态: {source.status.value if source.status else '未知'}\n"
                )
            files.append(str(readme_path))
        except OSError as exc:
            errors.append(f"写入 README 失败: {exc}")

    # ---- Assets 不再复制 ----

    return {
        "exported_documents": len(documents),
        "target_dir": str(base_dir),
        "files": files,
        "errors": errors,
    }
