"""Summarize handler: 读取转录 Document → LLM 总结 → 追加到 Document。"""

import json
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from research_os.config import settings
from research_os.models.document import Document
from research_os.models.pipeline_job import JobType, PipelineJob
from research_os.models.source import Source
from research_os.services.pipeline import write_job_log
from research_os.services.video_summarizer import summarize_transcript
from research_os.worker.handlers import register

logger = logging.getLogger(__name__)


@register(JobType.SUMMARIZE)
async def handle_summarize(db: AsyncSession, job: PipelineJob) -> None:
    """对转录文本执行 LLM 总结，结果追加到转录 Document。

    input_refs:
        document_id: 转录 Document ID（来自 TRANSCRIBE job 的 output）

    output_refs:
        summary_document_id: 与输入相同的 document_id
        skipped: 若未启用 LLM 总结则为 True
    """

    # 检查是否启用 LLM 总结
    if not settings.video_summarize_enabled:
        write_job_log(job.id, "Video summarization is disabled, skipping")
        job.output_refs = {
            "document_id": job.input_refs.get("document_id") if job.input_refs else None,
            "skipped": True,
        }
        return

    source = await db.get(Source, job.source_id)
    if source is None:
        raise ValueError(f"Source {job.source_id} not found")

    input_refs = job.input_refs or {}
    document_id = input_refs.get("document_id")
    if not document_id:
        raise ValueError("Missing document_id in input_refs")

    # 获取转录 Document
    doc = await db.get(Document, document_id)
    if doc is None:
        raise ValueError(f"Document {document_id} not found")

    # 读取 segments 元数据
    segments_json = doc.doc_metadata
    if not segments_json:
        raise ValueError(f"Document {document_id} has no segments metadata")

    try:
        segments = json.loads(segments_json)
    except json.JSONDecodeError as e:
        raise ValueError(f"Failed to parse segments JSON: {e}")

    if not segments:
        raise ValueError("Segments list is empty")

    write_job_log(
        job.id,
        f"Summarizing {len(segments)} segments (style={settings.video_summarize_prompt_style}) for video: {source.title or source.url}",
    )

    # 调用 LLM 总结
    video_title = source.title or ""
    try:
        summary = await summarize_transcript(
            transcript_segments=segments,
            video_title=video_title,
            prompt_style=settings.video_summarize_prompt_style,
        )
    except Exception as e:
        logger.exception("Video summarization failed")
        raise RuntimeError(f"Summarization failed: {e}")

    if not summary:
        raise RuntimeError("Summarization returned empty result")

    # 用总结内容替换转写文本（而非追加）
    doc.content = summary

    await db.commit()
    await db.refresh(doc)

    job.output_refs = {
        "document_id": doc.id,
        "summary_length": len(summary),
    }

    write_job_log(
        job.id,
        f"Summarization complete: {len(summary)} chars, replaced transcript in document {doc.id}",
    )
