"""端到端测试：URL 导入 → Worker 处理 → 验证结果。"""

import hashlib
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.main import app
from research_os.models import Chunk, Document, Source, SourceStatus, PipelineJob, JobStatus, JobType
from research_os.services.pipeline import create_job, mark_job_success, worker_loop

# 确保 handler 已注册
import research_os.worker  # noqa: F401


E2E_HTML = """<!DOCTYPE html>
<html>
<head><title>E2E Test Article</title></head>
<body>
<article>
<h1>End-to-End Testing Guide</h1>
<section>
<p>End-to-end testing is a methodology used to test whether the flow of an application
is performing as designed from start to finish. The purpose of carrying out end-to-end
tests is to identify system dependencies and to ensure that the right information is
passed between various system components.</p>
<p>This article covers the fundamentals of E2E testing, including its benefits,
challenges, and best practices for implementation in modern software development.</p>
</section>
</article>
</body>
</html>"""


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.mark.asyncio
async def test_full_e2e_flow(db: AsyncSession, tmp_path, httpx_mock):
    """完整 E2E 流程：创建 Source → 触发处理 → Worker 执行 → 验证结果。"""
    import uuid

    test_url = f"https://e2e-test.example.com/article-{uuid.uuid4().hex[:8]}"

    # Mock HTTP 响应
    httpx_mock.add_response(
        url=test_url,
        html=E2E_HTML,
        headers={"content-type": "text/html; charset=utf-8"},
    )

    # 1. 创建 Source
    src = Source(type="article", url=test_url, status=SourceStatus.NEW)
    db.add(src)
    await db.commit()
    source_id = src.id
    assert src.status == SourceStatus.NEW

    # 2. 触发 fetch Job
    fetch_job = await create_job(db, source_id, JobType.FETCH)
    assert fetch_job.status == JobStatus.PENDING

    # 3. 手动触发 Worker 执行（模拟 worker loop 的处理逻辑）
    from research_os.services.pipeline import acquire_lock, process_job
    from research_os.worker.handlers import run_handler

    # 执行 fetch
    acquired = await acquire_lock(db, fetch_job, "e2e-test-worker")
    assert acquired
    await run_handler(db, fetch_job)
    await mark_job_success(db, fetch_job)

    # 4. 验证 fetch 结果
    await db.refresh(fetch_job)
    assert fetch_job.status == JobStatus.SUCCESS
    assert fetch_job.output_refs is not None
    assert "asset_id" in fetch_job.output_refs

    # 5. 验证 Asset 已创建
    await db.refresh(src, ["assets"])
    assert len(src.assets) == 1
    assert src.assets[0].asset_type.value == "html"
    assert src.assets[0].checksum is not None

    # 6. 标题自动提取
    assert src.title == "E2E Test Article"

    # 7. 级联的 parse Job 已创建
    stmt = select(PipelineJob).where(
        PipelineJob.source_id == source_id,
        PipelineJob.job_type == JobType.PARSE,
    )
    result = await db.execute(stmt)
    parse_job = result.scalar_one_or_none()
    assert parse_job is not None
    assert parse_job.status == JobStatus.PENDING

    # 8. 执行 parse
    acquired = await acquire_lock(db, parse_job, "e2e-test-worker")
    assert acquired
    await run_handler(db, parse_job)
    await mark_job_success(db, parse_job)

    # 9. 验证 parse 结果
    await db.refresh(parse_job)
    assert parse_job.status == JobStatus.SUCCESS

    # 10. 验证 Document 已创建
    await db.refresh(src, ["documents"])
    assert len(src.documents) == 1
    doc = src.documents[0]
    assert doc.parser == "trafilatura"
    assert doc.content is not None
    assert len(doc.content) > 20  # 有有效正文
    assert "end-to-end testing" in doc.content.lower()

    # 11. Source 状态应该已更新为 PARSED
    assert src.status == SourceStatus.PARSED


@pytest.mark.asyncio
async def test_api_e2e_flow(client: AsyncClient):
    """通过 API 的完整 CRUD 流程测试（不经过 Worker）。"""
    import uuid

    uid = uuid.uuid4().hex[:8]
    test_url = f"https://e2e-api.example.com/{uid}"

    # 1. 创建 Collection
    resp = await client.post("/api/collections", json={"name": f"E2E-{uid}"})
    assert resp.status_code == 201
    collection_id = resp.json()["id"]

    # 2. 创建 Source
    resp = await client.post(
        "/api/sources",
        json={"url": test_url, "collection_id": collection_id},
    )
    assert resp.status_code == 201
    source_id = resp.json()["id"]

    # 3. 查看 Source 详情（创建时已自动触发 FETCH job）
    resp = await client.get(f"/api/sources/{source_id}")
    assert resp.status_code == 200
    detail = resp.json()
    assert detail["url"] == test_url
    assert detail["collection_id"] == collection_id
    assert detail["status"] == "fetching"  # 自动触发
    assert len(detail["pipeline_jobs"]) == 1  # FETCH job 已创建

    # 4. 重复触发应返回 409（已有自动创建的 pending FETCH job）
    resp = await client.post(f"/api/sources/{source_id}/process")
    assert resp.status_code == 409

    # 5. 查看 Job 列表
    resp = await client.get(f"/api/sources/{source_id}/jobs")
    assert resp.status_code == 200
    jobs = resp.json()
    assert len(jobs) == 1  # 仅自动创建的 FETCH job

    # 6. Source 状态应为 fetching
    resp = await client.get(f"/api/sources/{source_id}")
    assert resp.status_code == 200
    detail = resp.json()
    assert detail["status"] == "fetching"


@pytest.mark.asyncio
async def test_full_e2e_phase2_flow(db: AsyncSession, httpx_mock):
    """Phase 2 E2E: fetch → parse → chunk → embed → search。"""
    import uuid

    test_url = f"https://e2e-phase2.example.com/article-{uuid.uuid4().hex[:8]}"

    # Mock HTML 下载
    E2E_PHASE2_HTML = """<!DOCTYPE html>
    <html>
    <head><title>Phase 2 E2E Test</title></head>
    <body>
    <article>
    <p>端到端测试是一种软件测试方法。它用于验证系统各个组件之间的交互是否正常。
    在分布式系统中，端到端测试尤为重要，因为它可以检测跨服务调用的问题。
    端到端测试的挑战包括环境搭建复杂、执行时间长、维护成本高。</p>
    <p>为了有效进行端到端测试，团队通常会采用自动化测试框架，如 Selenium 或 Playwright。
    这些工具可以模拟用户操作，验证整个应用流程是否符合预期。</p>
    </article>
    </body>
    </html>"""

    httpx_mock.add_response(
        url=test_url,
        html=E2E_PHASE2_HTML,
        headers={"content-type": "text/html; charset=utf-8"},
    )

    from research_os.services.pipeline import acquire_lock, create_job, mark_job_success
    from research_os.worker.handlers import run_handler

    # 1. 创建 Source
    src = Source(type="article", url=test_url, status=SourceStatus.NEW)
    db.add(src)
    await db.commit()
    source_id = src.id

    # 2. Fetch
    fetch_job = await create_job(db, source_id, JobType.FETCH)
    await acquire_lock(db, fetch_job, "e2e-worker")
    await run_handler(db, fetch_job)
    await mark_job_success(db, fetch_job)

    # 确认 parse job 已级联创建
    stmt = select(PipelineJob).where(
        PipelineJob.source_id == source_id,
        PipelineJob.job_type == JobType.PARSE,
    )
    result = await db.execute(stmt)
    parse_job = result.scalar_one_or_none()
    assert parse_job is not None

    # 3. 执行 Parse
    await acquire_lock(db, parse_job, "e2e-worker")
    await run_handler(db, parse_job)
    await mark_job_success(db, parse_job)

    # 查找 Document
    doc_stmt = select(Document).where(Document.source_id == source_id)
    result = await db.execute(doc_stmt)
    doc = result.scalar_one()

    # 4. 直接创建 Chunk job（含 document_id）
    chunk_job = await create_job(
        db, source_id, JobType.CHUNK,
        input_refs={"document_id": doc.id},
    )
    await acquire_lock(db, chunk_job, "e2e-worker")
    await run_handler(db, chunk_job)
    await mark_job_success(db, chunk_job)

    # 确认 Document 有 chunks
    doc_stmt = select(Document).where(Document.source_id == source_id)
    result = await db.execute(doc_stmt)
    doc = result.scalar_one()
    assert doc is not None

    chunks_stmt = select(Chunk).where(Chunk.document_id == doc.id)
    result = await db.execute(chunks_stmt)
    chunks = result.scalars().all()
    assert len(chunks) >= 1
    assert all(c.content_hash is not None for c in chunks)

    # 5. 确认 embed job 已级联创建
    stmt = select(PipelineJob).where(
        PipelineJob.source_id == source_id,
        PipelineJob.job_type == JobType.EMBED,
    )
    result = await db.execute(stmt)
    embed_job = result.scalar_one_or_none()
    assert embed_job is not None, "EMBED job should be cascaded from CHUNK"

    # 6. 直接设置 chunk embedding（模拟 embed handler 完成后的状态）
    # 使用与 search mock 一致的 [0.1]*1536，确保余弦相似度 > 0
    import struct
    mock_embedding_bytes = struct.pack("f" * 1536, *([0.1] * 1536))
    for c in chunks:
        c.embedding = mock_embedding_bytes
        c.embedding_model = "test-model"
    await db.commit()
    # 手动标记 embed job 成功 + source status
    embed_job.status = JobStatus.SUCCESS
    embed_job.finished_at = None
    src.status = SourceStatus.INDEXED
    await db.commit()

    # 7. Source 状态应为 INDEXED
    await db.refresh(src)
    assert src.status == SourceStatus.INDEXED

    # 8. 验证 search API 可用（mock embedding，共享测试数据库）
    from research_os.models.base import get_db
    from research_os.api import search as search_module

    app.dependency_overrides[get_db] = lambda: db
    try:
        with patch(
            "research_os.api.search.embed_texts",
            new=AsyncMock(return_value=[[0.1] * 1536]),
        ):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post("/api/search", json={"query": "端到端测试", "top_k": 5})
                assert resp.status_code == 200
                data = resp.json()
                assert len(data["results"]) >= 1
                assert data["results"][0]["source_id"] == source_id
    finally:
        app.dependency_overrides.clear()
