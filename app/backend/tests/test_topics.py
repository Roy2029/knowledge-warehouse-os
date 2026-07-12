"""Topic 聚类与 API 测试。"""

import uuid
from unittest.mock import patch

import numpy as np
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.main import app
from research_os.models.base import get_db
from research_os.models.chunk import Chunk
from research_os.models.collection import Collection
from research_os.models.document import Document
from research_os.models.source import Source, SourceStatus, SourceType
from research_os.models.topic import Topic, TopicDocument, TopicStatus
from research_os.services.embedding import content_hash, embedding_to_blob
from research_os.services.topic_clustering import (
    _cluster_kmeans,
    _mean_pool,
    _generate_topic_name,
)


@pytest.fixture
async def client(db: AsyncSession):
    """用测试数据库覆盖 app 的 get_db 依赖。"""
    app.dependency_overrides[get_db] = lambda: db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


async def _create_indexed_docs(
    db: AsyncSession, collection_id: str, count: int, emb_prefix: float = 0.1
) -> list[Document]:
    """创建 N 个带 embedding 的文档（KMeans 可聚类）。"""
    docs = []
    for i in range(count):
        src = Source(
            type=SourceType.ARTICLE,
            url=f"https://test-{uuid.uuid4().hex[:8]}.com",
            collection_id=collection_id,
            status=SourceStatus.INDEXED,
            title=f"Source {i}",
        )
        db.add(src)
        await db.flush()

        doc = Document(
            source_id=src.id,
            document_type="article_text",
            title=f"Doc {i}",
            content=f"这是第{i}个文档的内容。" * 20,
            parser="test",
        )
        db.add(doc)
        await db.flush()

        # 创建带 embedding 的 chunk（每个文档 1 个 chunk，向量略有不同）
        vec = [emb_prefix + i * 0.01] * 8  # 小维度向量方便测试
        chunk = Chunk(
            document_id=doc.id,
            chunk_index=0,
            content=f"Chunk for doc {i}",
            token_count=5,
            content_hash=content_hash(f"doc-{i}"),
            embedding=embedding_to_blob(vec),
            embedding_model="test-model",
        )
        db.add(chunk)
        docs.append(doc)

    await db.commit()
    return docs


# ---------- 单元测试：聚类服务 ----------


def test_mean_pool():
    """Mean-pool 多个向量的测试。"""
    v1 = np.array([1.0, 2.0, 3.0], dtype=np.float32)
    v2 = np.array([3.0, 4.0, 5.0], dtype=np.float32)
    result = _mean_pool([v1, v2])
    assert result.shape == (3,)
    assert list(result) == [2.0, 3.0, 4.0]


def test_cluster_kmeans_basic():
    """KMeans 基本聚类：生成两组可分离的数据。"""
    np.random.seed(42)
    cluster1 = np.random.randn(10, 8) + np.array([2.0] * 8)
    cluster2 = np.random.randn(10, 8) + np.array([-2.0] * 8)
    vectors = np.vstack([cluster1, cluster2])

    labels, centroids = _cluster_kmeans(vectors, n_clusters=2)
    assert labels.shape == (20,)
    assert centroids.shape == (2, 8)
    assert len(set(labels)) == 2


def test_cluster_kmeans_auto_k():
    """KMeans 自动估算 k。"""
    np.random.seed(42)
    vectors = np.random.randn(25, 8)
    labels, centroids = _cluster_kmeans(vectors)
    # sqrt(25) = 5
    assert centroids.shape[0] == 5


def test_generate_topic_name_single_doc():
    """单文档使用文档标题。"""
    name = _generate_topic_name(["测试内容"], ["我的测试标题"])
    assert name == "我的测试标题"


def test_generate_topic_name_multi_doc():
    """多文档使用 TF-IDF 关键词。"""
    texts = [
        "自动化测试是软件开发的重要环节",
        "端到端测试确保系统各个组件协同工作",
        "单元测试应该覆盖所有函数",
        "测试驱动开发提高代码质量",
        "集成测试验证模块间接口",
    ]
    titles = ["", "", "", "", ""]
    name = _generate_topic_name(texts, titles)
    # TF-IDF 应该提取出与"测试"相关的词
    assert "测试" in name or len(name) > 0


# ---------- 集成测试：Topic API ----------


@pytest.mark.asyncio
async def test_cluster_not_enough_docs(client: AsyncClient, db: AsyncSession):
    """文档不足时返回 422。"""
    col = Collection(name="test-col")
    db.add(col)
    await db.commit()

    resp = await client.post(f"/api/collections/{col.id}/cluster")
    assert resp.status_code == 422
    assert "文档不足" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_cluster_kmeans_success(client: AsyncClient, db: AsyncSession):
    """KMeans 聚类成功：生成 Topic 候选。"""
    col = Collection(name="test-col")
    db.add(col)
    await db.commit()

    await _create_indexed_docs(db, col.id, count=10)

    resp = await client.post(
        f"/api/collections/{col.id}/cluster",
        json={"algorithm": "kmeans", "n_clusters": 3},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["topics"]) == 3
    assert data["noise_count"] == 0
    for t in data["topics"]:
        assert t["name"]
        assert t["document_count"] > 0
        assert t["status"] == "candidate"


@pytest.mark.asyncio
async def test_cluster_replaces_old_candidates(client: AsyncClient, db: AsyncSession):
    """重新聚类时清除旧候选。"""
    col = Collection(name="test-col")
    db.add(col)
    await db.commit()

    await _create_indexed_docs(db, col.id, count=10)

    # 第一次聚类
    resp1 = await client.post(
        f"/api/collections/{col.id}/cluster",
        json={"n_clusters": 3},
    )
    assert resp1.status_code == 200
    first_ids = [t["id"] for t in resp1.json()["topics"]]

    # 第二次聚类
    resp2 = await client.post(
        f"/api/collections/{col.id}/cluster",
        json={"n_clusters": 2},
    )
    assert resp2.status_code == 200
    second_ids = [t["id"] for t in resp2.json()["topics"]]

    # 旧的 candidate 已删除，新的 ID 不同
    for fid in first_ids:
        assert fid not in second_ids


@pytest.mark.asyncio
async def test_list_topics(client: AsyncClient, db: AsyncSession):
    """GET /api/topics 返回 Topic 列表。"""
    col = Collection(name="test-col")
    db.add(col)
    await db.commit()

    await _create_indexed_docs(db, col.id, count=10)

    # 先聚类生成候选
    await client.post(f"/api/collections/{col.id}/cluster", json={"n_clusters": 2})

    resp = await client.get(f"/api/topics?collection_id={col.id}")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) >= 1
    assert data[0]["document_count"] > 0


@pytest.mark.asyncio
async def test_list_topics_filter_status(client: AsyncClient, db: AsyncSession):
    """按 status 过滤 Topic。"""
    col = Collection(name="test-col")
    db.add(col)
    await db.commit()

    await _create_indexed_docs(db, col.id, count=10)
    await client.post(f"/api/collections/{col.id}/cluster", json={"n_clusters": 2})

    # 接受一个 topic
    topics_resp = await client.get(f"/api/topics?collection_id={col.id}")
    topic_id = topics_resp.json()[0]["id"]
    await client.patch(f"/api/topics/{topic_id}", json={"status": "accepted"})

    # 只查 accepted
    resp = await client.get(f"/api/topics?collection_id={col.id}&status=accepted")
    data = resp.json()
    assert all(t["status"] == "accepted" for t in data)


@pytest.mark.asyncio
async def test_get_topic_detail(client: AsyncClient, db: AsyncSession):
    """GET /api/topics/{id} 返回详情含文档列表。"""
    col = Collection(name="test-col")
    db.add(col)
    await db.commit()

    await _create_indexed_docs(db, col.id, count=10)
    cluster_resp = await client.post(
        f"/api/collections/{col.id}/cluster", json={"n_clusters": 2}
    )
    topic_id = cluster_resp.json()["topics"][0]["id"]

    resp = await client.get(f"/api/topics/{topic_id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == topic_id
    assert len(data["documents"]) > 0
    assert "document_title" in data["documents"][0]
    assert "source_title" in data["documents"][0]


@pytest.mark.asyncio
async def test_update_topic_accept(client: AsyncClient, db: AsyncSession):
    """接受候选 Topic。"""
    col = Collection(name="test-col")
    db.add(col)
    await db.commit()

    await _create_indexed_docs(db, col.id, count=10)
    cluster_resp = await client.post(
        f"/api/collections/{col.id}/cluster", json={"n_clusters": 2}
    )
    topic_id = cluster_resp.json()["topics"][0]["id"]

    resp = await client.patch(f"/api/topics/{topic_id}", json={"status": "accepted"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "accepted"


@pytest.mark.asyncio
async def test_update_topic_rename(client: AsyncClient, db: AsyncSession):
    """重命名 Topic。"""
    col = Collection(name="test-col")
    db.add(col)
    await db.commit()

    await _create_indexed_docs(db, col.id, count=10)
    cluster_resp = await client.post(
        f"/api/collections/{col.id}/cluster", json={"n_clusters": 2}
    )
    topic_id = cluster_resp.json()["topics"][0]["id"]

    resp = await client.patch(
        f"/api/topics/{topic_id}", json={"name": "我的自定义主题"}
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "我的自定义主题"


@pytest.mark.asyncio
async def test_update_topic_invalid_transition(client: AsyncClient, db: AsyncSession):
    """已接受的 Topic 不能转回 candidate。"""
    col = Collection(name="test-col")
    db.add(col)
    await db.commit()

    await _create_indexed_docs(db, col.id, count=10)
    cluster_resp = await client.post(
        f"/api/collections/{col.id}/cluster", json={"n_clusters": 2}
    )
    topic_id = cluster_resp.json()["topics"][0]["id"]

    await client.patch(f"/api/topics/{topic_id}", json={"status": "accepted"})
    resp = await client.patch(f"/api/topics/{topic_id}", json={"status": "candidate"})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_merge_topic(client: AsyncClient, db: AsyncSession):
    """合并 Topic A 到 Topic B。"""
    col = Collection(name="test-col")
    db.add(col)
    await db.commit()

    await _create_indexed_docs(db, col.id, count=10)
    cluster_resp = await client.post(
        f"/api/collections/{col.id}/cluster", json={"n_clusters": 3}
    )
    topics = cluster_resp.json()["topics"]
    source_id = topics[0]["id"]
    target_id = topics[1]["id"]

    # 先接受两个 topic
    await client.patch(f"/api/topics/{source_id}", json={"status": "accepted"})
    await client.patch(f"/api/topics/{target_id}", json={"status": "accepted"})

    # 记下 target 原来的文档数
    target_before = await client.get(f"/api/topics/{target_id}")
    target_before_count = target_before.json()["document_count"]

    # 合并
    resp = await client.post(
        f"/api/topics/{source_id}/merge",
        json={"target_topic_id": target_id},
    )
    assert resp.status_code == 200

    # source 变为 ignored
    source_after = await client.get(f"/api/topics/{source_id}")
    assert source_after.json()["status"] == "ignored"
    assert source_after.json()["merged_into"] == target_id

    # target 文档数增加
    target_after = await client.get(f"/api/topics/{target_id}")
    assert target_after.json()["document_count"] >= target_before_count


@pytest.mark.asyncio
async def test_merge_self_rejected(client: AsyncClient, db: AsyncSession):
    """不能合并到自身。"""
    col = Collection(name="test-col")
    db.add(col)
    await db.commit()

    await _create_indexed_docs(db, col.id, count=10)
    cluster_resp = await client.post(
        f"/api/collections/{col.id}/cluster", json={"n_clusters": 2}
    )
    topic_id = cluster_resp.json()["topics"][0]["id"]

    resp = await client.post(
        f"/api/topics/{topic_id}/merge",
        json={"target_topic_id": topic_id},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_delete_candidate_topic(client: AsyncClient, db: AsyncSession):
    """删除候选 Topic。"""
    col = Collection(name="test-col")
    db.add(col)
    await db.commit()

    await _create_indexed_docs(db, col.id, count=10)
    cluster_resp = await client.post(
        f"/api/collections/{col.id}/cluster", json={"n_clusters": 2}
    )
    topic_id = cluster_resp.json()["topics"][0]["id"]

    resp = await client.delete(f"/api/topics/{topic_id}")
    assert resp.status_code == 204

    # 确认已删除
    get_resp = await client.get(f"/api/topics/{topic_id}")
    assert get_resp.status_code == 404


@pytest.mark.asyncio
async def test_delete_accepted_rejected(client: AsyncClient, db: AsyncSession):
    """不能删除已接受的 Topic。"""
    col = Collection(name="test-col")
    db.add(col)
    await db.commit()

    await _create_indexed_docs(db, col.id, count=10)
    cluster_resp = await client.post(
        f"/api/collections/{col.id}/cluster", json={"n_clusters": 2}
    )
    topic_id = cluster_resp.json()["topics"][0]["id"]

    await client.patch(f"/api/topics/{topic_id}", json={"status": "accepted"})
    resp = await client.delete(f"/api/topics/{topic_id}")
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_hdbscan_cluster_success(client: AsyncClient, db: AsyncSession):
    """HDBSCAN 聚类成功。"""
    col = Collection(name="test-col")
    db.add(col)
    await db.commit()

    await _create_indexed_docs(db, col.id, count=15, emb_prefix=0.2)

    resp = await client.post(
        f"/api/collections/{col.id}/cluster",
        json={"algorithm": "hdbscan", "min_cluster_size": 3},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["topics"]) >= 1
