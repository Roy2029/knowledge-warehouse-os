"""API 集成测试。"""

import pytest
from httpx import ASGITransport, AsyncClient

from research_os.main import app


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.mark.asyncio
async def test_health(client: AsyncClient):
    resp = await client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_create_and_list_collections(client: AsyncClient):
    # 创建
    resp = await client.post("/api/collections", json={"name": "Test Collection"})
    assert resp.status_code == 201
    data = resp.json()
    assert data["name"] == "Test Collection"
    assert data["source_count"] == 0

    # 列表
    resp = await client.get("/api/collections")
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) >= 1


@pytest.mark.asyncio
async def test_create_source(client: AsyncClient):
    import uuid

    uid = uuid.uuid4().hex[:8]
    resp = await client.post(
        "/api/sources",
        json={"url": f"https://example.com/test-article-{uid}", "type": "article"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["platform"] == "example.com"


@pytest.mark.asyncio
async def test_create_duplicate_source(client: AsyncClient):
    import uuid

    uid = uuid.uuid4().hex[:8]
    url = f"https://example.com/dup-{uid}"
    resp1 = await client.post("/api/sources", json={"url": url})
    assert resp1.status_code == 201

    resp2 = await client.post("/api/sources", json={"url": url})
    assert resp2.status_code == 409


@pytest.mark.asyncio
async def test_list_sources_with_filters(client: AsyncClient):
    import uuid

    uid = uuid.uuid4().hex[:8]
    await client.post("/api/sources", json={"url": f"https://a.com/filter-{uid}"})
    resp = await client.get("/api/sources", params={"status": "fetching"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] >= 1


@pytest.mark.asyncio
async def test_get_source_detail(client: AsyncClient):
    import uuid

    uid = uuid.uuid4().hex[:8]
    resp = await client.post("/api/sources", json={"url": f"https://example.com/detail-{uid}"})
    source_id = resp.json()["id"]
    resp = await client.get(f"/api/sources/{source_id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == source_id
    assert "assets" in data
    assert "documents" in data
    assert "pipeline_jobs" in data


@pytest.mark.asyncio
async def test_trigger_process(client: AsyncClient):
    import uuid

    uid = uuid.uuid4().hex[:8]
    resp = await client.post("/api/sources", json={"url": f"https://example.com/trigger-{uid}"})
    source_id = resp.json()["id"]

    # 创建 source 时已自动 enqueue FETCH job，重复调用 /process 应返回 409
    resp = await client.post(f"/api/sources/{source_id}/process")
    assert resp.status_code == 409
    assert "活跃" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_retry_source(client: AsyncClient):
    import uuid

    uid = uuid.uuid4().hex[:8]
    resp = await client.post("/api/sources", json={"url": f"https://example.com/retry-{uid}"})
    source_id = resp.json()["id"]

    # 创建 source 时已自动 enqueue FETCH job，/retry 应返回 409
    resp = await client.post(f"/api/sources/{source_id}/retry")
    assert resp.status_code == 409
    assert "活跃" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_source_jobs_and_documents(client: AsyncClient):
    import uuid

    uid = uuid.uuid4().hex[:8]
    resp = await client.post("/api/sources", json={"url": f"https://example.com/jobs-{uid}"})
    source_id = resp.json()["id"]

    # Jobs
    resp = await client.get(f"/api/sources/{source_id}/jobs")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)

    # Documents
    resp = await client.get(f"/api/sources/{source_id}/documents")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_document_not_found(client: AsyncClient):
    resp = await client.get("/api/documents/nonexistent")
    assert resp.status_code == 404


# --- Collection update & delete ---


@pytest.mark.asyncio
async def test_update_collection(client: AsyncClient):
    # 创建
    resp = await client.post("/api/collections", json={"name": "Original Name", "description": "Original Desc"})
    assert resp.status_code == 201
    col_id = resp.json()["id"]

    # 更新
    resp = await client.patch(f"/api/collections/{col_id}", json={"name": "Updated Name", "description": "Updated Desc"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["name"] == "Updated Name"
    assert data["description"] == "Updated Desc"


@pytest.mark.asyncio
async def test_delete_collection_unlinks_sources(client: AsyncClient):
    # 创建 Collection
    resp = await client.post("/api/collections", json={"name": "To Delete"})
    assert resp.status_code == 201
    col_id = resp.json()["id"]

    # 创建 Source 并关联到 Collection
    import uuid
    uid = uuid.uuid4().hex[:8]
    resp = await client.post("/api/sources", json={
        "url": f"https://example.com/delete-test-{uid}",
        "collection_id": col_id,
    })
    assert resp.status_code == 201
    source_id = resp.json()["id"]
    assert resp.json()["collection_id"] == col_id

    # 删除 Collection
    resp = await client.delete(f"/api/collections/{col_id}")
    assert resp.status_code == 204

    # 验证 Collection 已删除
    resp = await client.get(f"/api/collections/{col_id}")
    assert resp.status_code == 404

    # 验证 Source 的 collection_id 已置空
    resp = await client.get(f"/api/sources/{source_id}")
    assert resp.status_code == 200
    assert resp.json()["collection_id"] is None


@pytest.mark.asyncio
async def test_delete_nonexistent_collection(client: AsyncClient):
    resp = await client.delete("/api/collections/nonexistent")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_update_nonexistent_collection(client: AsyncClient):
    resp = await client.patch("/api/collections/nonexistent", json={"name": "X"})
    assert resp.status_code == 404


# --- Source update (collection_id 移入移出) ---


@pytest.mark.asyncio
async def test_move_source_into_collection(client: AsyncClient):
    import uuid
    uid = uuid.uuid4().hex[:8]

    # 创建 Collection
    resp = await client.post("/api/collections", json={"name": f"Target Col {uid}"})
    assert resp.status_code == 201
    col_id = resp.json()["id"]

    # 创建不带 collection 的 Source
    resp = await client.post("/api/sources", json={"url": f"https://example.com/move-{uid}"})
    assert resp.status_code == 201
    source_id = resp.json()["id"]
    assert resp.json()["collection_id"] is None

    # 移入
    resp = await client.patch(f"/api/sources/{source_id}", json={"collection_id": col_id})
    assert resp.status_code == 200
    assert resp.json()["collection_id"] == col_id

    # 移出
    resp = await client.patch(f"/api/sources/{source_id}", json={"collection_id": None})
    assert resp.status_code == 200
    assert resp.json()["collection_id"] is None


@pytest.mark.asyncio
async def test_move_source_to_nonexistent_collection(client: AsyncClient):
    import uuid
    uid = uuid.uuid4().hex[:8]

    resp = await client.post("/api/sources", json={"url": f"https://example.com/bad-col-{uid}"})
    assert resp.status_code == 201
    source_id = resp.json()["id"]

    resp = await client.patch(f"/api/sources/{source_id}", json={"collection_id": "nonexistent"})
    assert resp.status_code == 400
    assert "Collection" in resp.json()["detail"]


# --- Video transcription pipeline enums ---


def test_video_source_type_and_status_enums():
    """验证 video Source 类型和新 status 枚举值可用。"""
    from research_os.models.source import SourceType, SourceStatus
    from research_os.models.pipeline_job import JobType

    assert JobType.EXTRACT_AUDIO.value == "extract_audio"
    assert JobType.TRANSCRIBE.value == "transcribe"
    assert SourceStatus.EXTRACTING_AUDIO.value == "extracting_audio"
    assert SourceStatus.EXTRACTED_AUDIO.value == "extracted_audio"
    assert SourceStatus.TRANSCRIBING.value == "transcribing"
    assert SourceType.VIDEO.value == "video"
