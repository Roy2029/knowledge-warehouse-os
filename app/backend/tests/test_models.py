"""数据模型单元测试。"""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.models import (
    Asset,
    AssetType,
    Collection,
    Document,
    DocumentType,
    JobStatus,
    JobType,
    PipelineJob,
    Source,
    SourceStatus,
    SourceType,
)


@pytest.mark.asyncio
async def test_create_collection(db: AsyncSession):
    c = Collection(name="Agent")
    db.add(c)
    await db.commit()
    assert c.id is not None
    assert c.name == "Agent"


@pytest.mark.asyncio
async def test_create_source_with_collection(db: AsyncSession):
    col = Collection(name="RAG")
    db.add(col)
    await db.commit()

    src = Source(
        type=SourceType.ARTICLE,
        url="https://example.com/test",
        title="Test Article",
        collection_id=col.id,
        status=SourceStatus.NEW,
    )
    db.add(src)
    await db.commit()

    assert src.id is not None
    assert src.collection_id == col.id
    assert src.status == SourceStatus.NEW


@pytest.mark.asyncio
async def test_create_asset_for_source(db: AsyncSession):
    src = Source(type=SourceType.ARTICLE, url="https://example.com", status=SourceStatus.NEW)
    db.add(src)
    await db.commit()

    asset = Asset(
        source_id=src.id,
        asset_type=AssetType.HTML,
        storage_uri="data/assets/abc123/page.html",
        mime_type="text/html",
        size=1024,
    )
    db.add(asset)
    await db.commit()

    assert asset.source_id == src.id
    assert asset.asset_type == AssetType.HTML


@pytest.mark.asyncio
async def test_create_document(db: AsyncSession):
    src = Source(type=SourceType.ARTICLE, url="https://example.com", status=SourceStatus.NEW)
    db.add(src)
    await db.commit()

    doc = Document(
        source_id=src.id,
        document_type=DocumentType.ARTICLE_TEXT,
        title="Extracted Article",
        content="# Hello World\n\nThis is extracted content.",
        language="zh",
        parser="trafilatura",
        quality_score=0.95,
    )
    db.add(doc)
    await db.commit()

    assert doc.source_id == src.id
    assert doc.parser == "trafilatura"


@pytest.mark.asyncio
async def test_pipeline_job_lifecycle(db: AsyncSession):
    src = Source(type=SourceType.ARTICLE, url="https://example.com", status=SourceStatus.NEW)
    db.add(src)
    await db.commit()

    job = PipelineJob(
        source_id=src.id,
        job_type=JobType.FETCH,
        status=JobStatus.PENDING,
    )
    db.add(job)
    await db.commit()

    assert job.status == JobStatus.PENDING
    assert job.attempts == 0

    # 模拟执行
    job.status = JobStatus.RUNNING
    job.locked_by = "worker-1"
    job.attempts = 1
    await db.commit()

    # 模拟成功
    job.status = JobStatus.SUCCESS
    await db.commit()
    assert job.status == JobStatus.SUCCESS


@pytest.mark.asyncio
async def test_source_cascade_relationships(db: AsyncSession):
    """测试 Source 关联 Asset/Document/Job 的级联关系。"""
    src = Source(type=SourceType.ARTICLE, url="https://example.com", status=SourceStatus.NEW)
    db.add(src)
    await db.commit()

    asset = Asset(source_id=src.id, asset_type=AssetType.HTML, storage_uri="/tmp/test.html")
    doc = Document(
        source_id=src.id,
        document_type=DocumentType.ARTICLE_TEXT,
        title="Doc",
    )
    job = PipelineJob(source_id=src.id, job_type=JobType.FETCH, status=JobStatus.PENDING)
    db.add_all([asset, doc, job])
    await db.commit()

    # 重新加载 Source 验证关联
    await db.refresh(src, ["assets", "documents", "pipeline_jobs"])
    assert len(src.assets) == 1
    assert len(src.documents) == 1
    assert len(src.pipeline_jobs) == 1
