"""Summarize handler: 读取转录/文章 Document → LLM 总结 → 替换 Document 内容。"""

import json
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from research_os.config import settings
from research_os.models.document import Document
from research_os.models.pipeline_job import JobType, PipelineJob
from research_os.models.source import Source, SourceType
from research_os.services.pipeline import write_job_log
from research_os.services.video_summarizer import summarize_article, summarize_transcript
from research_os.worker.handlers import register

logger = logging.getLogger(__name__)


@register(JobType.SUMMARIZE)
async def handle_summarize(db: AsyncSession, job: PipelineJob) -> None:
    """对转录文本或文章内容执行 LLM 总结，结果替换 Document 内容。

    支持两种内容类型：
    - 视频转录：读取 doc.doc_metadata 中的 segments 数据
    - 文章/笔记（XHS）：直接读取 doc.content 纯文本

    input_refs:
        document_id: Document ID

    output_refs:
        document_id: 与输入相同的 document_id
        summary_length: 总结长度
        skipped: 若未启用 LLM 总结则为 True
    """

    # 检查是否启用 LLM 总结
    if not settings.video_summarize_enabled:
        write_job_log(job.id, "LLM summarization is disabled, skipping")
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

    # 获取 Document
    doc = await db.get(Document, document_id)
    if doc is None:
        raise ValueError(f"Document {document_id} not found")

    # 判断内容类型：有 segments 元数据 → 视频转录；否则 → 文章/笔记
    segments_json = doc.doc_metadata
    has_segments = bool(segments_json)

    if has_segments:
        # ── 视频转录总结 ──
        try:
            segments = json.loads(segments_json)
        except json.JSONDecodeError as e:
            raise ValueError(f"Failed to parse segments JSON: {e}")

        if not segments:
            raise ValueError("Segments list is empty")

        write_job_log(
            job.id,
            f"Summarizing {len(segments)} segments (style={settings.video_summarize_prompt_style}) "
            f"for video: {source.title or source.url}",
        )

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
    else:
        # ── 文章/笔记总结（XHS 等） ──
        text = doc.content or ""
        if not text.strip():
            write_job_log(job.id, "Document content is empty, skipping summarization")
            job.output_refs = {
                "document_id": doc.id,
                "summary_length": 0,
                "skipped": True,
            }
            return

        title = source.title or doc.title or ""
        write_job_log(
            job.id,
            f"Summarizing article ({len(text)} chars): {title or 'untitled'}",
        )

        try:
            summary = await summarize_article(
                text=text,
                title=title,
            )
        except Exception as e:
            logger.exception("Article summarization failed")
            # 文章总结失败不影响后续流程，保留原文并继续
            write_job_log(job.id, f"Article summarization failed (continuing with original content): {e}")
            job.output_refs = {
                "document_id": doc.id,
                "summary_length": 0,
                "skipped": True,
            }
            return

    if not summary:
        write_job_log(job.id, "Summarization returned empty result, keeping original content")
        job.output_refs = {
            "document_id": doc.id,
            "summary_length": 0,
            "skipped": True,
        }
        return

    # 用总结内容替换原文本
    doc.content = summary

    await db.commit()
    await db.refresh(doc)

    job.output_refs = {
        "document_id": doc.id,
        "summary_length": len(summary),
    }

    write_job_log(
        job.id,
        f"Summarization complete: {len(summary)} chars, replaced content in document {doc.id}",
    )
