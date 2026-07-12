"""Embed handler —— 为 Chunk 生成向量 embedding。"""

import logging
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.models.chunk import Chunk
from research_os.models.pipeline_job import JobType, PipelineJob
from research_os.services.embedding import generate_chunk_embedding
from research_os.worker.handlers import register

logger = logging.getLogger(__name__)


@register(JobType.EMBED)
async def handle_embed(db: AsyncSession, job: PipelineJob) -> None:
    """处理 EMBED Job：遍历 chunk_ids → 去重 → 调用 embedding API → 更新 chunk。

    支持断点续传：已存在 embedding 的 chunk 会被跳过。
    """
    input_refs = job.input_refs or {}
    chunk_ids = input_refs.get("chunk_ids", [])

    if not chunk_ids:
        raise ValueError("EMBED job missing chunk_ids in input_refs")

    # 加载所有 chunk
    stmt = select(Chunk).where(Chunk.id.in_(chunk_ids))
    result = await db.execute(stmt)
    chunks = list(result.scalars().all())

    if not chunks:
        raise ValueError("No chunks found for the given chunk_ids")

    embedded_count = 0
    skipped_count = 0
    failed_ids: list[str] = []

    for chunk in chunks:
        try:
            # 跳过已存在 embedding 的 chunk（去重 / 断点续传）
            if chunk.embedding is not None:
                skipped_count += 1
                continue

            await generate_chunk_embedding(db, chunk)
            embedded_count += 1
        except Exception as exc:
            logger.error("Failed to embed chunk %s: %s", chunk.id, exc)
            failed_ids.append(chunk.id)

    await db.commit()

    # 如果有失败的，抛出异常让 pipeline 处理重试
    if failed_ids:
        raise RuntimeError(
            f"Failed to embed {len(failed_ids)}/{len(chunks)} chunks: {failed_ids[:5]}..."
        )

    job.output_refs = {
        "embedded_count": embedded_count,
        "skipped_count": skipped_count,
    }

    logger.info(
        "Embed job done: %d embedded, %d skipped, %d failed",
        embedded_count,
        skipped_count,
        len(failed_ids),
    )
