"""搜索 API 测试。"""

import uuid
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.main import app
from research_os.models.base import get_db
from research_os.models.chunk import Chunk
from research_os.models.document import Document
from research_os.models.source import Source, SourceStatus, SourceType
from research_os.services.embedding import content_hash, embedding_to_blob


@pytest.fixture
async def client(db: AsyncSession):
    """用测试数据库覆盖 app 的 get_db 依赖。"""
    app.dependency_overrides[get_db] = lambda: db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
async def indexed_source(db: AsyncSession):
    """创建带有 document 和 chunk（含 embedding）的 source。"""
    uid = uuid.uuid4().hex[:8]
    src = Source(
        type=SourceType.ARTICLE,
        url=f"https://test-{uid}.com",
        status=SourceStatus.INDEXED,
        title="Test Source",
    )
    db.add(src)
    await db.commit()

    doc = Document(
        source_id=src.id,
        document_type="article_text",
        title="Test Document",
        content="端到端测试是一种软件测试方法。它用于验证系统各个组件之间的交互。",
        parser="trafilatura",
    )
    db.add(doc)
    await db.commit()

    # 创建 chunk 带有简单向量 [0.1, 0.2, ...]
    chunk = Chunk(
        document_id=doc.id,
        chunk_index=0,
        content="端到端测试是一种软件测试方法。",
        token_count=5,
        content_hash=content_hash("端到端测试是一种软件测试方法。"),
        embedding=embedding_to_blob([0.1] * 1536),  # 模拟 1536 维
        embedding_model="test-model",
    )
    db.add(chunk)
    await db.commit()

    return src


@pytest.mark.asyncio
async def test_search_empty_when_no_embeddings(client: AsyncClient):
    """没有 embedding 数据时返回空结果。"""
    resp = await client.post("/api/search", json={"query": "测试"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["query"] == "测试"
    assert data["results"] == []


@pytest.mark.asyncio
async def test_search_requires_query(client: AsyncClient):
    """缺少 query 参数返回 422。"""
    resp = await client.post("/api/search", json={"top_k": 10})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_search_returns_results(client: AsyncClient, indexed_source: Source):
    """搜索返回余弦相似度排序的结果。"""
    with patch(
        "research_os.api.search.embed_texts",
        new=AsyncMock(return_value=[[0.1] * 1536]),
    ):
        resp = await client.post("/api/search", json={"query": "测试", "top_k": 5})
    assert resp.status_code == 200
    data = resp.json()
    assert data["query"] == "测试"
    assert len(data["results"]) >= 1
    assert "chunk_id" in data["results"][0]
    assert "score" in data["results"][0]


@pytest.mark.asyncio
async def test_search_collection_filter(client: AsyncClient, db: AsyncSession):
    """按 collection_id 过滤搜索结果。"""
    import uuid

    uid = uuid.uuid4().hex[:8]

    # 创建两个 collection
    from research_os.models.collection import Collection

    col1 = Collection(name=f"col1-{uid}")
    col2 = Collection(name=f"col2-{uid}")
    db.add_all([col1, col2])
    await db.commit()

    # col1 下的 source
    src1 = Source(type=SourceType.ARTICLE, url=f"https://c1-{uid}.com", collection_id=col1.id, status=SourceStatus.INDEXED)
    db.add(src1)
    await db.commit()

    doc1 = Document(source_id=src1.id, document_type="article_text", title="C1 Doc", content="col1 content", parser="test")
    db.add(doc1)
    await db.commit()

    chunk1 = Chunk(
        document_id=doc1.id, chunk_index=0, content="col1",
        token_count=1, content_hash=content_hash("col1"),
        embedding=embedding_to_blob([0.1] * 1536), embedding_model="test",
    )
    db.add(chunk1)
    await db.commit()

    with patch(
        "research_os.api.search.embed_texts",
        new=AsyncMock(return_value=[[0.1] * 1536]),
    ):
        # 搜索 col1
        resp = await client.post("/api/search", json={"query": "test", "collection_id": col1.id})
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["results"]) >= 1

        # 搜索 col2（应空）
        resp = await client.post("/api/search", json={"query": "test", "collection_id": col2.id})
        assert resp.status_code == 200
        data = resp.json()
        assert data["results"] == []


@pytest.mark.asyncio
async def test_search_top_k_limit(client: AsyncClient, indexed_source: Source):
    """top_k 参数限制返回数量。"""
    with patch(
        "research_os.api.search.embed_texts",
        new=AsyncMock(return_value=[[0.1] * 1536]),
    ):
        resp = await client.post("/api/search", json={"query": "测试", "top_k": 1})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["results"]) <= 1


@pytest.mark.asyncio
async def test_document_chunks_endpoint(client: AsyncClient, db: AsyncSession, indexed_source: Source):
    """GET /api/documents/{id}/chunks 返回 chunk 列表（不含 embedding）。"""
    from sqlalchemy import select as sa_select
    from sqlalchemy.orm import selectinload

    # 重新加载 source 以获取 documents（share same session via dependency_overrides）
    stmt = sa_select(Source).where(Source.id == indexed_source.id).options(selectinload(Source.documents))
    result = await db.execute(stmt)
    src = result.scalar_one()
    doc = src.documents[0]
    resp = await client.get(f"/api/documents/{doc.id}/chunks")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data, list)
    assert len(data) >= 1
    assert "embedding" not in data[0]  # ChunkResponse 不含 embedding 字段
    assert "content" in data[0]
    assert "chunk_index" in data[0]
