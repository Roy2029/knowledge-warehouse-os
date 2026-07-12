"""分块、Embedding、去重 单元测试。"""

from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.models.chunk import Chunk
from research_os.models.document import Document
from research_os.models.pipeline_job import JobType, PipelineJob
from research_os.models.source import Source, SourceStatus, SourceType
from research_os.services.chunking import split_text
from research_os.services.embedding import (
    blob_to_embedding,
    content_hash,
    embedding_to_blob,
    generate_chunk_embedding,
)
from research_os.services.pipeline import acquire_lock, create_job, mark_job_success
from research_os.worker.chunk_handler import handle_chunk
from research_os.worker.embed_handler import handle_embed

# 确保 handler 已注册
import research_os.worker  # noqa: F401


# ---------- Fixtures ----------


@pytest.fixture
async def source(db: AsyncSession):
    src = Source(type=SourceType.ARTICLE, url="https://example.com", status=SourceStatus.NEW)
    db.add(src)
    await db.commit()
    return src


@pytest.fixture
async def document(db: AsyncSession, source: Source):
    doc = Document(
        source_id=source.id,
        document_type="article_text",
        title="Test Document",
        content="这是第一段内容。这是第二段内容。这是第三段内容。",
        parser="trafilatura",
    )
    db.add(doc)
    await db.commit()
    return doc


# ---------- 11.1 Chunk 模型 CRUD ----------


@pytest.mark.asyncio
async def test_chunk_crud(db: AsyncSession, document: Document):
    """创建、读取 Chunk 记录。"""
    chunk = Chunk(
        document_id=document.id,
        chunk_index=0,
        content="test content",
        token_count=3,
        content_hash=content_hash("test content"),
    )
    db.add(chunk)
    await db.commit()

    # 读取
    stmt = select(Chunk).where(Chunk.document_id == document.id)
    result = await db.execute(stmt)
    chunks = result.scalars().all()
    assert len(chunks) == 1
    assert chunks[0].chunk_index == 0
    assert chunks[0].content == "test content"


@pytest.mark.asyncio
async def test_chunk_document_relationship(db: AsyncSession, document: Document):
    """Chunk 通过 document 关系访问 Document。"""
    chunk = Chunk(
        document_id=document.id,
        chunk_index=0,
        content="test",
        token_count=1,
        content_hash=content_hash("test"),
    )
    db.add(chunk)
    await db.commit()
    await db.refresh(chunk, ["document"])
    assert chunk.document.id == document.id
    assert chunk.document.title == "Test Document"


# ---------- 11.2 split_text ----------


@pytest.mark.asyncio
async def test_split_short_text():
    """短文本不分块。"""
    result = split_text("Hello world", chunk_size=500, chunk_overlap=100)
    assert len(result) == 1
    assert result[0] == "Hello world"


@pytest.mark.asyncio
async def test_split_long_text():
    """长文本分块。"""
    # 构造超过 chunk_size 的文本
    text = ("第一段内容。" * 100)  # ~600 chars
    result = split_text(text, chunk_size=300, chunk_overlap=50)
    assert len(result) >= 2
    # 所有块非空
    assert all(len(c) > 0 for c in result)


@pytest.mark.asyncio
async def test_split_empty_text():
    """空文本返回空列表。"""
    result = split_text("")
    assert result == []


# ---------- 11.3 Embedding BLOB 序列化 ----------


@pytest.mark.asyncio
async def test_embedding_blob_roundtrip():
    """BLOB 序列化和反序列化往返正确。"""
    original = [0.1, 0.2, 0.3, 0.4, 0.5]
    blob = embedding_to_blob(original)
    restored = blob_to_embedding(blob)
    assert len(restored) == len(original)
    for a, b in zip(original, restored):
        assert abs(a - b) < 0.0001


@pytest.mark.asyncio
async def test_content_hash_deterministic():
    """相同内容产生相同哈希。"""
    h1 = content_hash("hello world")
    h2 = content_hash("hello world")
    assert h1 == h2
    assert len(h1) == 64  # SHA256 hex


@pytest.mark.asyncio
async def test_content_hash_different():
    """不同内容产生不同哈希。"""
    h1 = content_hash("hello")
    h2 = content_hash("world")
    assert h1 != h2


# ---------- 11.4 Embed handler ----------


@pytest.mark.asyncio
async def test_embed_handler_with_mock(db: AsyncSession, document: Document):
    """使用 mock embed_texts 测试 embed handler（避免加载真实本地模型）。"""
    # 创建 chunk
    chunk = Chunk(
        document_id=document.id,
        chunk_index=0,
        content="test content for embedding",
        token_count=6,
        content_hash=content_hash("test content for embedding"),
    )
    db.add(chunk)
    await db.commit()
    await db.refresh(chunk)

    # 创建 embed job
    job = PipelineJob(
        source_id=document.source_id,
        job_type=JobType.EMBED,
        input_refs={"chunk_ids": [chunk.id]},
    )
    db.add(job)
    await db.commit()

    # 直接 mock embed_texts 避免加载真实模型
    with patch(
        "research_os.services.embedding.embed_texts",
        new=AsyncMock(return_value=[[0.1, 0.2, 0.3, 0.4, 0.5]]),
    ):
        await handle_embed(db, job)

    await db.refresh(chunk)
    assert chunk.embedding is not None
    assert chunk.embedding_model == "bge-small-zh"


# ---------- 11.5 Chunk handler ----------


@pytest.mark.asyncio
async def test_chunk_handler(db: AsyncSession, document: Document):
    """测试 chunk handler 正确分块并创建记录。"""
    job = PipelineJob(
        source_id=document.source_id,
        job_type=JobType.CHUNK,
        input_refs={"document_id": document.id},
    )
    db.add(job)
    await db.commit()

    await handle_chunk(db, job)
    await db.commit()

    assert job.output_refs is not None
    assert "chunk_ids" in job.output_refs
    assert len(job.output_refs["chunk_ids"]) >= 1

    # 验证 chunk 已创建
    stmt = select(Chunk).where(Chunk.document_id == document.id).order_by(Chunk.chunk_index)
    result = await db.execute(stmt)
    chunks = result.scalars().all()
    assert len(chunks) == job.output_refs["chunk_count"]
    # 所有 chunk 有 content_hash
    assert all(c.content_hash and len(c.content_hash) == 64 for c in chunks)


@pytest.mark.asyncio
async def test_chunk_handler_idempotent(db: AsyncSession, document: Document):
    """重复执行 chunk handler 不会产生重复记录。"""
    # 第一次
    job1 = PipelineJob(
        source_id=document.source_id,
        job_type=JobType.CHUNK,
        input_refs={"document_id": document.id},
    )
    db.add(job1)
    await db.commit()
    await handle_chunk(db, job1)
    await db.commit()
    first_count = job1.output_refs["chunk_count"]

    # 第二次（幂等：先删再建）
    job2 = PipelineJob(
        source_id=document.source_id,
        job_type=JobType.CHUNK,
        input_refs={"document_id": document.id},
    )
    db.add(job2)
    await db.commit()
    await handle_chunk(db, job2)
    await db.commit()

    # 数量相同，无重复
    stmt = select(Chunk).where(Chunk.document_id == document.id)
    result = await db.execute(stmt)
    chunks = result.scalars().all()
    assert len(chunks) == first_count


# ---------- Embedding 去重 ----------


@pytest.mark.asyncio
async def test_embedding_dedup(db: AsyncSession, document: Document):
    """相同 content_hash 的 chunk 复用已有 embedding。"""
    content = "duplicate content for testing"
    hash_val = content_hash(content)

    # 第一个 chunk（有 embedding）
    chunk1 = Chunk(
        document_id=document.id,
        chunk_index=0,
        content=content,
        token_count=5,
        content_hash=hash_val,
        embedding=embedding_to_blob([0.1, 0.2, 0.3]),
        embedding_model="test-model",
    )
    db.add(chunk1)
    await db.commit()

    # 第二个 chunk（相同 content_hash，无 embedding）
    chunk2 = Chunk(
        document_id=document.id,
        chunk_index=1,
        content=content,
        token_count=5,
        content_hash=hash_val,
    )
    db.add(chunk2)
    await db.commit()

    # 为 chunk2 生成 embedding（应找到缓存）
    await generate_chunk_embedding(db, chunk2, model="test-model")
    await db.commit()
    await db.refresh(chunk2)

    assert chunk2.embedding is not None
    assert chunk2.embedding_model == "test-model"
    # 确认复用了相同的 embedding
    assert chunk2.embedding == chunk1.embedding
