"""Topic 聚类服务 —— 文档向量聚合、KMeans/HDBSCAN 聚类、TF-IDF 主题命名。"""

import logging
import math
import re

import numpy as np
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import TfidfVectorizer

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from research_os.models.chunk import Chunk
from research_os.models.document import Document
from research_os.models.source import Source
from research_os.models.topic import Topic, TopicDocument, TopicStatus
from research_os.services.embedding import blob_to_embedding, embedding_to_blob

logger = logging.getLogger(__name__)

# 中文和英文关键词提取的正则模式
_WORD_PATTERN = re.compile(r"[一-鿿]{2,}|[a-zA-Z]{3,}")

# 中文停用词表（常见无实际语义的助词、连词、介词等）
_STOP_WORDS: set[str] = {
    # 助词
    "的", "了", "着", "过", "之", "所", "等", "是", "在", "有",
    # 连词
    "和", "与", "及", "或", "而", "且", "但", "并", "以及", "及其",
    # 介词
    "对", "把", "被", "从", "由", "向", "往", "朝", "到", "在",
    "以", "为", "于", "给", "让", "叫", "跟", "同", "比",
    # 代词
    "这", "那", "哪", "我", "你", "他", "她", "它", "们",
    "自己", "什么", "怎么", "这样", "那样", "这么", "那么",
    "这个", "那个", "这些", "那些", "这里", "那里",
    # 副词
    "不", "没", "很", "都", "也", "就", "还", "只", "才",
    "已经", "曾经", "正在", "将要", "立刻", "马上", "渐渐",
    "非常", "十分", "更加", "比较", "稍微", "再三",
    "大约", "大概", "差不多", "可能", "也许", "也许",
    "一起", "一定", "必须", "能够", "可以", "应该", "应当",
    # 助动词
    "会", "能", "要", "想", "可能", "需要", "觉得", "认为",
    # 量词
    "个", "种", "些", "点", "些", "次", "回", "遍",
    # 时间词
    "今天", "明天", "昨天", "现在", "过去", "未来", "以前", "以后",
    "时候", "时间", "目前", "当前",
    # 其他虚词/泛指
    "其", "则", "又", "再", "更", "仍", "共", "该", "可", "否",
    "上面", "下面", "里面", "外面", "当中", "其中",
    "例如", "比如", "包括", "作为", "对于", "关于", "根据", "按照",
    "进行", "使用", "通过", "可以", "需要",
    "方面", "问题", "情况", "方式", "方法", "过程",
    "主要", "重要", "基本", "一般", "具体", "相关",
}
# 单字词过滤（除了有明确含义的，如 RAG 等专有名词可能单字出现）
_SINGLE_CHAR_STOP: set[str] = {
    "的", "了", "是", "在", "和", "与", "对", "把", "被", "从",
    "由", "向", "到", "以", "为", "于", "给", "让", "叫",
    "这", "那", "哪", "我", "你", "他", "她", "它",
    "不", "没", "很", "都", "也", "就", "还", "只", "才",
    "个", "种", "些", "点", "次", "回", "会", "能", "要",
    "其", "则", "又", "再", "更", "仍", "共", "该", "可",
    "嗯", "啊", "吧", "呢", "吗", "呀", "哦",
}


def _mean_pool(chunk_vectors: list[np.ndarray]) -> np.ndarray:
    """对多个 chunk 向量做 mean-pool 得到单个文档向量。"""
    if not chunk_vectors:
        raise ValueError("chunk_vectors must not be empty")
    return np.mean(np.stack(chunk_vectors), axis=0)


async def _get_document_vectors(
    db: AsyncSession, collection_id: str
) -> tuple[list[str], list[str], np.ndarray]:
    """获取 Collection 内所有已索引文档的向量。

    通过 source → document → chunk 链路，收集每个文档的 chunk embeddings，
    做 mean-pool 得到文档级向量。

    Returns:
        (doc_ids, doc_titles, doc_vectors):
            doc_ids: 文档 ID 列表
            doc_titles: 文档标题列表
            doc_vectors: (n_docs, dim) numpy 数组
    """
    # 1. 获取该 Collection 下所有有 embedding 的 chunk（eager load document + source）
    stmt = (
        select(Chunk)
        .join(Document, Chunk.document_id == Document.id)
        .join(Source, Document.source_id == Source.id)
        .options(
            selectinload(Chunk.document).selectinload(Document.source),
        )
        .where(
            Source.collection_id == collection_id,
            Chunk.embedding.isnot(None),
        )
        .order_by(Document.id, Chunk.chunk_index)
    )
    result = await db.execute(stmt)
    chunks = list(result.unique().scalars().all())

    if not chunks:
        return [], [], np.array([])

    # 2. 按 document_id 分组
    doc_chunks: dict[str, list[Chunk]] = {}
    doc_titles: dict[str, str] = {}
    for chunk in chunks:
        doc_id = chunk.document_id
        if doc_id not in doc_chunks:
            doc_chunks[doc_id] = []
        doc_chunks[doc_id].append(chunk)
        # 获取标题（document 已 eager loaded）
        if doc_id not in doc_titles:
            doc = chunk.document
            title = doc.title if doc else None
            doc_titles[doc_id] = title or ""

    # 3. Mean-pool 每个文档的 chunk embeddings
    doc_ids: list[str] = []
    doc_title_list: list[str] = []
    doc_vectors: list[np.ndarray] = []

    for doc_id, doc_chunk_list in doc_chunks.items():
        chunk_vectors = [
            blob_to_embedding(c.embedding)
            for c in doc_chunk_list
            if c.embedding is not None
        ]
        if not chunk_vectors:
            continue
        doc_ids.append(doc_id)
        doc_title_list.append(doc_titles.get(doc_id, ""))
        doc_vectors.append(_mean_pool(chunk_vectors))

    if not doc_vectors:
        return [], [], np.array([])

    return doc_ids, doc_title_list, np.stack(doc_vectors)


def _cluster_kmeans(
    vectors: np.ndarray,
    n_clusters: int | None = None,
    random_state: int = 42,
) -> tuple[np.ndarray, np.ndarray]:
    """KMeans 聚类。

    Args:
        vectors: (n, dim) 输入向量矩阵。
        n_clusters: 聚类数，默认 min(sqrt(n), n) 且至少为 2。
        random_state: 随机种子。

    Returns:
        (labels, centroids): labels 为 (n,) 数组，centroids 为 (k, dim) 数组。
    """
    n = vectors.shape[0]
    if n_clusters is None:
        n_clusters = max(2, min(int(math.sqrt(n)), n))
    n_clusters = max(2, min(n_clusters, n))

    logger.info("Running KMeans: n_samples=%d, n_clusters=%d", n, n_clusters)

    kmeans = KMeans(n_clusters=n_clusters, n_init="auto", random_state=random_state)
    labels = kmeans.fit_predict(vectors)
    centroids = kmeans.cluster_centers_

    return labels, centroids


def _cluster_hdbscan(
    vectors: np.ndarray,
    min_cluster_size: int = 5,
) -> tuple[np.ndarray, int]:
    """HDBSCAN 聚类。

    Args:
        vectors: (n, dim) 输入向量矩阵。
        min_cluster_size: 最小 cluster 大小。

    Returns:
        (labels, noise_count): labels 为 (n,) 数组（-1 表示 noise），
        noise_count 为 noise 文档数。
    """
    import hdbscan as hdbscan_lib

    n = vectors.shape[0]
    logger.info(
        "Running HDBSCAN: n_samples=%d, min_cluster_size=%d", n, min_cluster_size
    )

    # HDBSCAN 不直接接受 random_state；设置 numpy seed 确保可复现
    np.random.seed(42)
    clusterer = hdbscan_lib.HDBSCAN(
        min_cluster_size=min_cluster_size,
        min_samples=min_cluster_size,
        metric="euclidean",
    )
    labels = clusterer.fit_predict(vectors)
    noise_count = int(np.sum(labels == -1))

    n_clusters = len(set(labels)) - (1 if -1 in labels else 0)
    logger.info(
        "HDBSCAN result: n_clusters=%d, noise_count=%d", n_clusters, noise_count
    )

    return labels, noise_count


def _generate_topic_name(doc_texts: list[str], doc_titles: list[str]) -> str:
    """用 TF-IDF 关键词提取生成主题名称。

    如果 cluster 只有 1 个文档，直接用文档标题。
    否则用 jieba 分词 + TF-IDF 提取 top 3 关键词，以顿号连接。
    自动过滤中文停用词和单字词。

    Args:
        doc_texts: 文档文本列表（用于 TF-IDF）。
        doc_titles: 文档标题列表。

    Returns:
        主题名称字符串。
    """
    if len(doc_titles) == 1 and doc_titles[0]:
        return doc_titles[0]

    # 尝试 jieba 分词 + TF-IDF
    try:
        import jieba

        # 对每个文档分词，过滤停用词和单字
        segmented = []
        for text in doc_texts:
            words = []
            for w in jieba.cut(text or ""):
                w = w.strip()
                if not w:
                    continue
                # 跳过长空白
                if len(w) == 0:
                    continue
                # 过滤单字停用词
                if len(w) == 1 and w in _SINGLE_CHAR_STOP:
                    continue
                # 过滤停用词
                if w in _STOP_WORDS:
                    continue
                words.append(w)
            segmented.append(" ".join(words))

        # 检查是否有足够的内容
        non_empty = [s for s in segmented if s.strip()]
        if not non_empty:
            raise ValueError("所有文档在过滤停用词后为空")

        # TF-IDF 提取关键词
        vectorizer = TfidfVectorizer(
            max_features=100,
            token_pattern=r"(?u)\b\w+\b",
        )
        tfidf_matrix = vectorizer.fit_transform(segmented)

        # 聚合所有文档的 TF-IDF 分数，取 top 5（再从中过滤后取 top 3）
        mean_scores = np.array(tfidf_matrix.mean(axis=0)).flatten()
        feature_names = vectorizer.get_feature_names_out()

        # 按分数排序，逐一检查是否为停用词，取前 3 个有效词
        top_indices_all = np.argsort(mean_scores)[::-1]
        top_words = []
        for idx in top_indices_all:
            word = feature_names[idx]
            if mean_scores[idx] <= 0:
                break
            if word in _STOP_WORDS:
                continue
            if len(word) <= 1 and word not in {"AI", "RAG", "C", "R", "Go", "C++"}:
                continue
            top_words.append(word)
            if len(top_words) >= 3:
                break

        if top_words:
            return "、".join(top_words)
    except Exception as exc:
        logger.warning("jieba TF-IDF naming failed: %s, falling back", exc)

    # Fallback: 使用第一个文档的标题
    if doc_titles and doc_titles[0]:
        return doc_titles[0]
    return "未命名主题"


async def _load_document_texts(
    db: AsyncSession, doc_ids: list[str]
) -> dict[str, str]:
    """批量加载文档内容用于关键词提取。"""
    stmt = select(Document).where(Document.id.in_(doc_ids))
    result = await db.execute(stmt)
    docs = {d.id: d for d in result.scalars().all()}
    return {did: (docs[did].content or "") if did in docs else "" for did in doc_ids}


async def run_clustering(
    db: AsyncSession,
    collection_id: str,
    algorithm: str = "kmeans",
    n_clusters: int | None = None,
    min_cluster_size: int = 5,
) -> dict:
    """执行聚类、清理旧候选、创建新 Topic。

    Args:
        db: 数据库 session。
        collection_id: Collection ID。
        algorithm: "kmeans" 或 "hdbscan"。
        n_clusters: KMeans 的 k 值（可选）。
        min_cluster_size: HDBSCAN 的 min_cluster_size（可选）。

    Returns:
        dict: {"topics": [...], "noise_count": int}
    """
    # 1. 获取文档向量
    doc_ids, doc_titles, vectors = await _get_document_vectors(db, collection_id)

    if vectors.shape[0] < 3:
        raise ValueError(
            f"文档不足，无法发现主题。当前已索引文档数：{vectors.shape[0]}，至少需要 3 个"
        )

    # 2. 执行聚类
    if algorithm == "hdbscan":
        labels, noise_count = _cluster_hdbscan(
            vectors, min_cluster_size=min_cluster_size
        )
        n_clusters_actual = len(set(labels)) - (1 if -1 in labels else 0)
        if n_clusters_actual == 0:
            raise ValueError(
                f"HDBSCAN 未发现任何 cluster（全部为 noise），"
                f"建议降低 min_cluster_size（当前 {min_cluster_size}）或使用 KMeans"
            )
    else:
        labels, centroids = _cluster_kmeans(vectors, n_clusters=n_clusters)
        noise_count = 0

    # 3. 删除该 Collection 下所有 candidate 状态的旧 Topic
    await db.execute(
        delete(TopicDocument).where(
            TopicDocument.topic_id.in_(
                select(Topic.id).where(
                    Topic.collection_id == collection_id,
                    Topic.status == TopicStatus.CANDIDATE,
                )
            )
        )
    )
    await db.execute(
        delete(Topic).where(
            Topic.collection_id == collection_id,
            Topic.status == TopicStatus.CANDIDATE,
        )
    )
    await db.flush()

    # 4. 加载文档内容用于命名
    doc_texts_map = await _load_document_texts(db, doc_ids)

    # 5. 为每个 cluster 创建 Topic
    unique_labels = sorted(set(labels))
    if -1 in unique_labels:
        unique_labels.remove(-1)

    created_topics = []
    for label in unique_labels:
        cluster_mask = labels == label
        cluster_doc_ids = [
            doc_ids[i] for i, m in enumerate(cluster_mask) if m
        ]
        cluster_doc_titles = [
            doc_titles[i] for i, m in enumerate(cluster_mask) if m
        ]
        cluster_doc_texts = [
            doc_texts_map.get(did, "") for did in cluster_doc_ids
        ]

        # 生成名称
        name = _generate_topic_name(cluster_doc_texts, cluster_doc_titles)

        # 计算 centroid（仅在 KMeans 时使用预计算值，HDBSCAN 时重新计算均值）
        if algorithm == "kmeans":
            centroid_blob = embedding_to_blob(centroids[label].tolist())
        else:
            cluster_vectors = vectors[cluster_mask]
            centroid_vec = np.mean(cluster_vectors, axis=0)
            centroid_blob = embedding_to_blob(centroid_vec.tolist())

        topic = Topic(
            collection_id=collection_id,
            name=name,
            status=TopicStatus.CANDIDATE,
            centroid_embedding=centroid_blob,
        )
        db.add(topic)
        await db.flush()

        # 创建文档关联
        for doc_id in cluster_doc_ids:
            db.add(TopicDocument(topic_id=topic.id, document_id=doc_id))

        created_topics.append({
            "id": topic.id,
            "name": topic.name,
            "document_count": len(cluster_doc_ids),
        })

    await db.commit()

    logger.info(
        "Clustering complete: algorithm=%s, n_topics=%d, noise=%d",
        algorithm,
        len(created_topics),
        noise_count,
    )

    return {"topics": created_topics, "noise_count": noise_count}
