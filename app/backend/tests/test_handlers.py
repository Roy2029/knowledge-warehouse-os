"""内容处理 Handler 单元测试。"""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.models.asset import Asset, AssetType
from research_os.models.pipeline_job import JobStatus, JobType, PipelineJob
from research_os.models.source import Source, SourceStatus, SourceType
from research_os.services.pipeline import create_job, mark_job_success
from research_os.worker.fetch_handler import handle_fetch
from research_os.worker.parse_handler import handle_parse


# 确保 handler 已注册
import research_os.worker  # noqa: F401


SAMPLE_HTML = """<!DOCTYPE html>
<html>
<head><title>Test Article</title></head>
<body>
<article>
<h1>Test Article Title</h1>
<p>This is the first paragraph of the test article. It contains meaningful content.</p>
<p>This is the second paragraph with more details about the subject matter.</p>
<p>And a third paragraph to make sure we have enough text for trafilatura to extract.</p>
</article>
</body>
</html>"""


@pytest.fixture
async def html_asset(db: AsyncSession, tmp_path):
    """创建一个 Source + HTML Asset 用于测试 parse。"""
    from research_os.config import settings

    src = Source(type=SourceType.ARTICLE, url="https://example.com/test", status=SourceStatus.NEW)
    db.add(src)
    await db.commit()

    # 写 HTML 文件
    source_dir = settings.assets_dir / src.id
    source_dir.mkdir(parents=True, exist_ok=True)
    asset_path = source_dir / "page.html"
    asset_path.write_text(SAMPLE_HTML, encoding="utf-8")

    asset = Asset(
        source_id=src.id,
        asset_type=AssetType.HTML,
        storage_uri=str(asset_path.relative_to(settings.data_dir)),
        mime_type="text/html",
        checksum="fake",
        size=len(SAMPLE_HTML),
    )
    db.add(asset)
    await db.commit()

    return src, asset


@pytest.mark.asyncio
async def test_parse_handler_creates_document(db: AsyncSession, html_asset):
    src, asset = html_asset

    job = await create_job(db, src.id, JobType.PARSE)
    await handle_parse(db, job)

    # 验证 Document 已创建
    await db.refresh(src, ["documents"])
    assert len(src.documents) == 1
    doc = src.documents[0]
    assert doc.document_type.value == "article_text"
    assert doc.parser == "trafilatura"
    assert doc.content is not None
    assert len(doc.content) > 10

    # 验证 quality_score
    assert doc.quality_score is not None
    assert 0 <= doc.quality_score <= 1.0


@pytest.mark.asyncio
async def test_parse_handler_sets_output_refs(db: AsyncSession, html_asset):
    src, asset = html_asset

    job = await create_job(db, src.id, JobType.PARSE)
    await handle_parse(db, job)

    assert job.output_refs is not None
    assert "document_id" in job.output_refs
    assert "content_length" in job.output_refs


@pytest.mark.asyncio
async def test_extract_metadata_from_html(db: AsyncSession):
    """测试元数据提取（通过 fetch_handler 的 _extract_metadata）。"""
    from research_os.worker.fetch_handler import _extract_metadata

    src = Source(type=SourceType.ARTICLE, url="https://example.com", status=SourceStatus.NEW)
    db.add(src)
    await db.commit()

    await _extract_metadata(src, SAMPLE_HTML)
    assert src.title == "Test Article"


@pytest.mark.asyncio
async def test_fetch_handler_with_mock(db: AsyncSession, httpx_mock):
    """使用 httpx_mock 测试 fetch handler。"""
    httpx_mock.add_response(
        url="https://example.com/fetch-test",
        html=SAMPLE_HTML,
        headers={"content-type": "text/html; charset=utf-8"},
    )

    src = Source(
        type=SourceType.ARTICLE,
        url="https://example.com/fetch-test",
        status=SourceStatus.NEW,
    )
    db.add(src)
    await db.commit()

    job = await create_job(db, src.id, JobType.FETCH)
    await handle_fetch(db, job)

    # 验证 Asset 已创建
    await db.refresh(src, ["assets"])
    assert len(src.assets) == 1
    assert src.assets[0].asset_type == AssetType.HTML
    assert src.assets[0].checksum is not None

    # 验证标题已提取
    assert src.title == "Test Article"
