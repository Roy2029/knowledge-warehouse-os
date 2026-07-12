"""Parse handler: 使用 trafilatura 提取正文为 Markdown，创建 Document。

支持从内容中提取 YAML Frontmatter 元信息（title, author, description），
自动更新 Source 字段，并将 YAML 从存储内容中剥离。
"""

import logging
import re
import yaml

import trafilatura
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.config import settings
from research_os.models.asset import Asset
from research_os.models.document import Document, DocumentType
from research_os.models.pipeline_job import JobType, PipelineJob
from research_os.models.source import Source
from research_os.services.pipeline import write_job_log
from research_os.worker.handlers import register

logger = logging.getLogger(__name__)

# YAML Frontmatter 模式：以 --- 开头，以 --- 结尾
_FRONTMATTER_RE = re.compile(r'^---\s*\n(.*?)\n---\s*\n', re.DOTALL)


def _extract_frontmatter(text: str) -> tuple[dict, str]:
    """从文本中提取 YAML Frontmatter 元信息。

    Returns:
        (metadata_dict, text_without_frontmatter)
        若文本不以 frontmatter 开头，返回 ({}, text)。
    """
    m = _FRONTMATTER_RE.match(text)
    if not m:
        return {}, text
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        return {}, text  # YAML 解析失败，保留原文
    if not isinstance(meta, dict):
        return {}, text
    stripped = text[m.end():]
    return meta, stripped


@register(JobType.PARSE)
async def handle_parse(db: AsyncSession, job: PipelineJob) -> None:
    """从 HTML Asset 提取正文，创建 Document。"""
    source = await db.get(Source, job.source_id)
    if source is None:
        raise ValueError(f"Source {job.source_id} not found")

    # 幂等：如果已有 Document，直接复用（重试场景）
    existing_stmt = select(Document).where(Document.source_id == job.source_id).limit(1)
    existing_result = await db.execute(existing_stmt)
    existing_doc = existing_result.scalar_one_or_none()
    if existing_doc is not None:
        write_job_log(job.id, f"Reusing existing document: {existing_doc.id}")
        job.output_refs = {
            "document_id": existing_doc.id,
            "content_length": len(existing_doc.content or ""),
        }
        await db.commit()
        return

    # 查找 HTML Asset（取最新一个，加 limit 避免重试时 MultipleResultsFound）
    stmt = (
        select(Asset)
        .where(Asset.source_id == job.source_id)
        .order_by(Asset.created_at.desc())
        .limit(1)
    )
    result = await db.execute(stmt)
    asset = result.scalar_one_or_none()

    if asset is None:
        raise ValueError(f"No HTML asset found for source {job.source_id}")

    # 读取 HTML 文件
    html_path = settings.data_dir / asset.storage_uri
    if not html_path.exists():
        raise FileNotFoundError(f"HTML file not found: {html_path}")

    html_content = html_path.read_text(encoding="utf-8")
    write_job_log(job.id, f"Parsing HTML: {len(html_content)} bytes")

    # trafilatura 提取正文
    extracted = trafilatura.extract(
        html_content,
        output_format="markdown",
        with_metadata=True,
        include_comments=False,
        include_tables=True,
    )

    if extracted is None or len(extracted.strip()) < 10:
        # 低质量或无正文
        quality_score = 0.0
        content = extracted or ""
        write_job_log(job.id, "Warning: trafilatura returned low-quality or empty content")
    else:
        quality_score = min(1.0, len(extracted) / 5000.0)  # 简单质量分
        content = extracted

    # 检测原文 YAML Frontmatter，提取 title 用于 Source 显示
    # 注意：不剥离 YAML，保留在 Document.content 中供 RAG 使用
    frontmatter, _ = _extract_frontmatter(content)
    if frontmatter:
        fm_title = frontmatter.get("title", "") or frontmatter.get("headline", "")
        fm_author = frontmatter.get("author", "") or frontmatter.get("byline", "")

        if fm_title and not source.title:
            source.title = fm_title[:512]
            write_job_log(job.id, f"Extracted title from YAML frontmatter: {source.title}")
        if fm_author and not source.author:
            source.author = fm_author[:255]

    # 创建 Document
    doc = Document(
        source_id=job.source_id,
        asset_id=asset.id,
        document_type=DocumentType.ARTICLE_TEXT,
        title=source.title,
        content=content,
        language=source.language or "unknown",
        parser="trafilatura",
        quality_score=quality_score,
    )
    db.add(doc)

    # 更新 output_refs
    job.output_refs = {
        "document_id": doc.id,
        "content_length": len(content),
        "quality_score": quality_score,
    }
    await db.commit()

    write_job_log(job.id, f"Created document: {doc.id}, quality={quality_score:.2f}")
