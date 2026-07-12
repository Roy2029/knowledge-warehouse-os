"""Chunk handler —— 将 Document 正文分块并创建 Chunk 记录。"""

import logging
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.models.chunk import Chunk
from research_os.models.document import Document
from research_os.models.pipeline_job import JobType, PipelineJob
from research_os.services.chunking import split_text
from research_os.services.embedding import content_hash
from research_os.worker.handlers import register

logger = logging.getLogger(__name__)


@register(JobType.CHUNK)
async def handle_chunk(db: AsyncSession, job: PipelineJob) -> None:
    """处理 CHUNK Job：加载 Document → 分块 → 创建 Chunk 记录。

    幂等：如果已有 Chunk，先删除再重新分块。
    """
    input_refs = job.input_refs or {}
    document_id = input_refs.get("document_id")

    # Fallback: 如果 cascade 未传递 document_id，从 source 的 documents 中查找
    if not document_id:
        doc_stmt = (
            select(Document)
            .where(Document.source_id == job.source_id)
            .order_by(Document.created_at.desc())
            .limit(1)
        )
        doc_result = await db.execute(doc_stmt)
        fallback_doc = doc_result.scalar_one_or_none()
        if fallback_doc:
            document_id = fallback_doc.id
            logger.warning(
                "CHUNK job %s fallback: got document_id=%s from source.documents",
                job.id, document_id,
            )
        else:
            raise ValueError("CHUNK job missing document_id in input_refs and no document found for source")

    # 加载 Document
    doc = await db.get(Document, document_id)
    if doc is None:
        raise ValueError(f"Document not found: {document_id}")

    if not doc.content:
        raise ValueError(f"Document {document_id} has no content")

    # 幂等：删除已有 Chunk
    await db.execute(delete(Chunk).where(Chunk.document_id == document_id))

    # 分块
    chunks_text = split_text(doc.content)
    if not chunks_text:
        raise ValueError(f"Document {document_id} produced no chunks")

    # 创建 Chunk 记录
    chunk_ids = []
    for i, text in enumerate(chunks_text):
        chunk = Chunk(
            document_id=document_id,
            chunk_index=i,
            content=text,
            token_count=max(1, len(text) // 4),  # 粗略估算：4 字符 ≈ 1 token
            content_hash=content_hash(text),
        )
        db.add(chunk)
        await db.flush()  # 获取 id
        chunk_ids.append(chunk.id)

    await db.commit()

    # 记录产出
    job.output_refs = {"chunk_ids": chunk_ids, "chunk_count": len(chunk_ids)}

    logger.info(
        "Document %s chunked into %d chunks",
        document_id,
        len(chunk_ids),
    )
