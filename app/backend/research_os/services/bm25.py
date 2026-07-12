"""BM25 关键词检索 + RRF 混合排序。"""

import logging

import numpy as np
from rank_bm25 import BM25Okapi

logger = logging.getLogger(__name__)

# RRF 融合常量
RRF_K = 60


def tokenize(text: str) -> list[str]:
    """用 jieba 分词（搜索引擎模式）。"""
    import jieba

    return list(jieba.cut_for_search(text)) if text else []


def build_bm25_index(
    chunks: list[tuple[str, str]],
) -> BM25Okapi | None:
    """从 chunk 列表构建 BM25 索引。

    Args:
        chunks: [(chunk_id, content), ...] 列表

    Returns:
        BM25Okapi 索引，如果 chunks 为空则返回 None
    """
    if not chunks:
        return None
    tokenized = [tokenize(content) for _, content in chunks]
    return BM25Okapi(tokenized)


def bm25_search(
    query: str,
    bm25: BM25Okapi,
    chunk_ids: list[str],
    top_k: int = 10,
) -> list[tuple[str, float]]:
    """BM25 检索并返回带分数的结果。

    Args:
        query: 搜索查询
        bm25: BM25 索引
        chunk_ids: 与索引顺序对应的 chunk ID 列表
        top_k: 返回结果数

    Returns:
        [(chunk_id, bm25_score), ...] 按分数降序排列
    """
    tokenized_query = tokenize(query)
    scores = bm25.get_scores(tokenized_query)

    # 排序取 top_k（BM25 分数越高越好）
    indices = np.argsort(scores)[::-1][:top_k]
    return [(chunk_ids[i], float(scores[i])) for i in indices if scores[i] > 0]


def rrf_fusion(
    vector_results: list[tuple[str, float]],
    bm25_results: list[tuple[str, float]],
    k: int = RRF_K,
) -> dict[str, float]:
    """RRF (Reciprocal Rank Fusion) 混合排序。

    score(d) = 1/(k + rank_vector) + 1/(k + rank_bm25)

    Args:
        vector_results: [(chunk_id, similarity_score), ...] 按分数降序
        bm25_results: [(chunk_id, bm25_score), ...] 按分数降序
        k: RRF 平滑常数，默认 60

    Returns:
        {chunk_id: rrf_score, ...}
    """
    rrf_scores: dict[str, float] = {}

    for rank, (chunk_id, _) in enumerate(vector_results, start=1):
        rrf_scores[chunk_id] = rrf_scores.get(chunk_id, 0) + 1.0 / (k + rank)

    for rank, (chunk_id, _) in enumerate(bm25_results, start=1):
        rrf_scores[chunk_id] = rrf_scores.get(chunk_id, 0) + 1.0 / (k + rank)

    return rrf_scores
