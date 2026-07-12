"""搜索 API —— 语义搜索 + BM25 关键词 + 混合检索。"""

import asyncio
import logging

import numpy as np
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from research_os.api.schemas import SearchRequest, SearchResponse, SearchResult
from research_os.models.base import get_db
from research_os.models.chunk import Chunk
from research_os.models.document import Document
from research_os.models.source import Source
from research_os.services.bm25 import build_bm25_index, bm25_search, rrf_fusion
from research_os.services.embedding import blob_to_embedding, embed_texts

logger = logging.getLogger(__name__)

router = APIRouter(tags=["search"])


async def _execute_with_retry(
    db: AsyncSession, stmt, max_retries: int = 3
):
    """执行查询，遇到 database is locked 时指数退避重试。"""
    for attempt in range(max_retries):
        try:
            return await db.execute(stmt)
        except OperationalError as e:
            if "database is locked" in str(e).lower() and attempt < max_retries - 1:
                wait = 0.1 * (2**attempt)  # 0.1s, 0.2s, 0.4s
                logger.warning(
                    "Database locked, retrying in %.1fs (attempt %d/%d)",
                    wait, attempt + 1, max_retries,
                )
                await asyncio.sleep(wait)
            else:
                raise


@router.post("/search", response_model=SearchResponse)
async def search(
    req: SearchRequest,
    db: AsyncSession = Depends(get_db),
):
    """搜索：支持 vector / bm25 / hybrid 三种策略。"""
    if not req.query.strip():
        raise HTTPException(status_code=422, detail="Query cannot be empty")

    top_k = req.top_k or 10

    # 加载 chunks（BM25 不需要 embedding，vector/hybrid 需要）
    need_embedding = req.strategy in ("vector", "hybrid")
    stmt = select(Chunk)
    if need_embedding:
        stmt = stmt.where(Chunk.embedding.isnot(None))
    stmt = stmt.options(
        joinedload(Chunk.document).joinedload(Document.source),
    )

    result = await _execute_with_retry(db, stmt)
    all_chunks = list(result.scalars().all())

    if not all_chunks:
        return SearchResponse(query=req.query, results=[])

    # 按 collection_id 过滤
    if req.collection_id:
        all_chunks = [
            c
            for c in all_chunks
            if c.document
            and c.document.source
            and c.document.source.collection_id == req.collection_id
        ]

    if not all_chunks:
        return SearchResponse(query=req.query, results=[])

    # 根据 strategy 执行检索
    if req.strategy == "bm25":
        ranked = _search_bm25(req.query, all_chunks, top_k)
    elif req.strategy == "vector":
        ranked = await _search_vector(req.query, all_chunks, top_k)
    else:  # hybrid
        ranked = await _search_hybrid(req.query, all_chunks, top_k)

    # 构建结果
    results = _build_results(ranked, all_chunks)

    return SearchResponse(query=req.query, results=results)


async def _search_vector(
    query: str,
    chunks: list[Chunk],
    top_k: int,
) -> list[tuple[Chunk, float]]:
    """向量语义检索。"""
    query_embeddings = await embed_texts([query])
    query_vec = np.array(query_embeddings[0], dtype=np.float32)

    chunk_vecs = np.array(
        [blob_to_embedding(c.embedding) for c in chunks], dtype=np.float32
    )

    query_norm = np.linalg.norm(query_vec)
    chunk_norms = np.linalg.norm(chunk_vecs, axis=1)
    denom = query_norm * chunk_norms
    denom = np.where(denom == 0, 1e-8, denom)

    scores = np.dot(chunk_vecs, query_vec) / denom
    top_indices = np.argsort(scores)[::-1][:top_k]

    return [(chunks[i], float(scores[i])) for i in top_indices if scores[i] > 0]


def _search_bm25(
    query: str,
    chunks: list[Chunk],
    top_k: int,
) -> list[tuple[Chunk, float]]:
    """BM25 关键词检索。"""
    items = [(c.id, c.content or "") for c in chunks]
    bm25 = build_bm25_index(items)
    if bm25 is None:
        return []

    chunk_ids = [c.id for c in chunks]
    scored = bm25_search(query, bm25, chunk_ids, top_k)

    # 构建 id → chunk 映射
    id_map = {c.id: c for c in chunks}
    return [(id_map[cid], score) for cid, score in scored if cid in id_map]


async def _search_hybrid(
    query: str,
    chunks: list[Chunk],
    top_k: int,
) -> list[tuple[Chunk, float]]:
    """混合检索：RRF 融合向量相似度和 BM25 分数。"""
    # 向量检索
    vector_ranked = await _search_vector(query, chunks, len(chunks))
    # BM25 检索
    bm25_ranked = _search_bm25(query, chunks, len(chunks))

    # RRF 融合
    vector_tuples = [(c.id, score) for c, score in vector_ranked]
    bm25_tuples = [(c.id, score) for c, score in bm25_ranked]
    rrf_scores = rrf_fusion(vector_tuples, bm25_tuples)

    # 排序
    sorted_items = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)[:top_k]

    id_map = {c.id: c for c in chunks}
    return [(id_map[cid], score) for cid, score in sorted_items if cid in id_map]


def _build_results(
    ranked: list[tuple[Chunk, float]],
    all_chunks: list[Chunk],
) -> list[SearchResult]:
    """将排序后的 chunk 列表构建为 SearchResult 列表。"""
    results: list[SearchResult] = []
    for chunk, score in ranked:
        doc = chunk.document
        src = doc.source if doc else None
        results.append(
            SearchResult(
                chunk_id=chunk.id,
                document_id=chunk.document_id,
                source_id=doc.source_id if doc else "",
                source_title=src.title if src else None,
                document_title=doc.title if doc else None,
                content=chunk.content[:200] if chunk.content else "",
                score=round(score, 4),
                chunk_index=chunk.chunk_index,
            )
        )
    return results
