"""Transcribe handler: 加载音频 → faster-whisper 转写 → 创建 Document。"""

import json
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from research_os.config import settings
from research_os.models.asset import Asset
from research_os.models.document import Document, DocumentType
from research_os.models.pipeline_job import JobType, PipelineJob
from research_os.models.source import Source
from research_os.services.pipeline import write_job_log
from research_os.services.transcription import is_whisper_available, transcribe_audio
from research_os.worker.handlers import register

logger = logging.getLogger(__name__)


@register(JobType.TRANSCRIBE)
async def handle_transcribe(db: AsyncSession, job: PipelineJob) -> None:
    """将音频文件转写为文本，创建 Document。

    input_refs:
        asset_id: 音频 Asset ID
        bvid: BV 号（可选，用于命名）

    output_refs:
        document_id: 创建的 Document ID
    """

    source = await db.get(Source, job.source_id)
    if source is None:
        raise ValueError(f"Source {job.source_id} not found")

    input_refs = job.input_refs or {}
    asset_id = input_refs.get("asset_id")
    if not asset_id:
        raise ValueError("Missing asset_id in input_refs")

    # 加载 Asset
    asset = await db.get(Asset, asset_id)
    if asset is None:
        raise ValueError(f"Asset {asset_id} not found")

    # 计算音频文件绝对路径
    from pathlib import Path

    audio_path = settings.data_dir / asset.storage_uri
    if not audio_path.exists():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    write_job_log(job.id, f"Transcribing audio: {audio_path} (asset={asset_id})")

    # 检查 faster-whisper 可用性
    if not is_whisper_available():
        raise ImportError("faster-whisper not installed")

    # 使用 config 中的设备、模型设置
    # model_size 优先从 job.input_refs 读取（支持 job 级别覆盖），fallback 到全局配置
    device = settings.whisper_device
    model_size = input_refs.get("model_size", settings.whisper_model_size)
    compute_type = settings.whisper_compute_type
    model_dir = settings.whisper_model_dir

    if model_dir:
        write_job_log(job.id, f"Using local Whisper model: {model_dir}")

    try:
        segments = transcribe_audio(
            str(audio_path),
            model_size=model_size,
            device=device,
            compute_type=compute_type,
            model_dir=model_dir,
            job_id=str(job.id),
        )
    except Exception as e:
        logger.exception("Transcription failed")
        raise RuntimeError(f"Transcription failed: {e}")

    if not segments:
        raise RuntimeError("Transcription returned empty result")

    # 拼接转写文本（不含时间轴标记）
    full_text = "\n\n".join(seg["content"] for seg in segments)

    # 序列化 segments 元数据（含时间戳，供视频总结等后续步骤使用）
    segments_json = json.dumps(segments, ensure_ascii=False)

    # 创建 Document
    doc = Document(
        source_id=job.source_id,
        asset_id=asset.id,
        document_type=DocumentType.TRANSCRIPT,
        title=f"Transcript: {source.title or source.url}",
        content=full_text,
        doc_metadata=segments_json,
        language="zh",
        parser="faster-whisper",
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)

    job.output_refs = {
        "document_id": doc.id,
        "segment_count": len(segments),
    }

    write_job_log(
        job.id,
        f"Transcription complete: {len(segments)} segments, document={doc.id}",
    )
