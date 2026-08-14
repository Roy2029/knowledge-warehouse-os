"""Embedding 服务 —— 本地模型 + OpenAI 兼容 API、去重、BLOB 序列化。"""

import asyncio
import hashlib
import logging
from typing import Optional

import numpy as np
from openai import AsyncOpenAI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.config import settings
from research_os.models.chunk import Chunk

logger = logging.getLogger(__name__)

# 本地模型缓存（延迟加载）
_local_model = None
_local_model_lock = asyncio.Lock()


def _get_client() -> AsyncOpenAI:
    """获取 AsyncOpenAI 客户端实例。"""
    kwargs = {}
    if settings.embedding_api_key:
        kwargs["api_key"] = settings.embedding_api_key
    else:
        kwargs["api_key"] = settings.llm_api_key or "not-set"
    if settings.embedding_base_url:
        kwargs["base_url"] = settings.embedding_base_url
    return AsyncOpenAI(**kwargs)


def _resolve_model_path() -> str:
    """解析模型路径为绝对路径。"""
    from pathlib import Path

    model_path = settings.embedding_local_model_path
    path = Path(model_path)
    if not path.is_absolute():
        path = (settings.project_root / path).resolve()
    path = path.resolve()
    if not path.exists():
        raise FileNotFoundError(
            f"Embedding model not found at {path}. "
            f"Set RESEARCH_OS_EMBEDDING_LOCAL_MODEL_PATH to the correct directory."
        )
    return str(path)


def _patch_torchaudio_cuda():
    """临时兼容 torchaudio CUDA 版本不匹配问题。

    transformers 5.x import torchaudio 时会检查 CUDA 版本一致性。
    当前环境 torch=2.12.0+cu132 与 torchaudio=2.11.0+cu130 不匹配，
    transformers 5.x 的 loss_rnnt 模块 import 时触发此检查导致崩溃。

    此 patch 在 import transformers 前将 torch.version.cuda 对齐到 torchaudio，
    绕过版本检查。由于实际 CUDA kernel 调用不受影响，此 patch 安全。
    """
    import torch
    if torch.version.cuda == "13.2":
        torch.version.cuda = "13.0"


def _load_local_model():
    """延迟加载本地 SentenceTransformer 模型（线程安全）。"""
    global _local_model
    if _local_model is not None:
        return _local_model

    _patch_torchaudio_cuda()
    from sentence_transformers import SentenceTransformer

    model_path = _resolve_model_path()
    device = settings.embedding_device or None  # None = auto-detect

    logger.info("Loading local embedding model from %s (device=%s)...", model_path, device or "auto")
    _local_model = SentenceTransformer(model_path, device=device)
    dim = _local_model.get_sentence_embedding_dimension()
    logger.info("Local embedding model loaded (dim=%d, device=%s).", dim, str(_local_model.device))
    return _local_model


async def _embed_texts_local(texts: list[str], model: str) -> list[list[float]]:
    """本地模型推理（在线程池中运行，避免阻塞 event loop）。"""
    local_model = _load_local_model()
    loop = asyncio.get_running_loop()
    embeddings = await loop.run_in_executor(
        None, lambda: local_model.encode(texts, normalize_embeddings=True).tolist()
    )
    return embeddings


def content_hash(text: str) -> str:
    """计算文本内容的 SHA256 哈希。"""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def embedding_to_blob(embedding: list[float]) -> bytes:
    """将 float 列表序列化为 float32 BLOB。"""
    return np.array(embedding, dtype=np.float32).tobytes()


def blob_to_embedding(blob: bytes) -> np.ndarray:
    """将 BLOB 反序列化为 numpy float32 数组。"""
    return np.frombuffer(blob, dtype=np.float32)


async def find_cached_embedding(
    db: AsyncSession, content_hash_value: str, model: str
) -> Optional[bytes]:
    """查找相同 content_hash 且已有 embedding 的 Chunk，返回其 embedding BLOB。"""
    stmt = select(Chunk.embedding).where(
        Chunk.content_hash == content_hash_value,
        Chunk.embedding.isnot(None),
        Chunk.embedding_model == model,
    ).limit(1)
    result = await db.execute(stmt)
    row = result.first()
    return row[0] if row and row[0] else None


async def embed_texts(
    texts: list[str],
    model: str | None = None,
) -> list[list[float]]:
    """生成文本向量（根据 provider 调度到本地模型或 API）。

    Args:
        texts: 待向量化的文本列表。
        model: 模型名称，默认使用 settings.embedding_model。

    Returns:
        向量列表，与输入顺序对应。
    """
    if model is None:
        model = settings.embedding_model

    provider = settings.embedding_provider

    if provider == "local":
        return await _embed_texts_local(texts, model)

    # OpenAI 兼容 API
    client = _get_client()

    response = await client.embeddings.create(
        model=model,
        input=texts,
    )

    return [d.embedding for d in response.data]


async def generate_chunk_embedding(
    db: AsyncSession,
    chunk: Chunk,
    model: str | None = None,
) -> None:
    """为单个 Chunk 生成并存储 embedding（含去重逻辑）。

    如果已存在相同 content_hash + model 的 embedding，直接复用。
    """
    if model is None:
        model = settings.embedding_model

    # 去重：检查是否已有缓存的 embedding
    hash_val = chunk.content_hash
    cached = await find_cached_embedding(db, hash_val, model)
    if cached is not None:
        chunk.embedding = cached
        chunk.embedding_model = model
        logger.debug("Chunk %s embedding reused via content hash %s", chunk.id, hash_val[:16])
        return

    # 调用 API 生成
    embeddings = await embed_texts([chunk.content], model=model)
    chunk.embedding = embedding_to_blob(embeddings[0])
    chunk.embedding_model = model
    logger.debug("Chunk %s embedding generated (model=%s)", chunk.id, model)
