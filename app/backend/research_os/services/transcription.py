"""faster-whisper 语音转写模块。

从 hongququ 项目迁移而来，提供音频转文本核心功能。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

# lazily import faster-whisper（仅在需要时加载）
_WHISPER_AVAILABLE: Optional[bool] = None


def is_whisper_available() -> bool:
    """检查 faster-whisper 是否已安装。"""
    global _WHISPER_AVAILABLE
    if _WHISPER_AVAILABLE is not None:
        return _WHISPER_AVAILABLE
    try:
        import faster_whisper  # noqa: F401
        _WHISPER_AVAILABLE = True
    except ImportError:
        _WHISPER_AVAILABLE = False
    return _WHISPER_AVAILABLE


def transcribe_audio(
    audio_path: str | Path,
    model_size: str = "small",
    device: str = "cuda",
    compute_type: str = "int8_float16",
    language: str = "zh",
    model_dir: str | None = None,
    job_id: str | None = None,
    progress_interval: int = 50,
) -> list[dict[str, Any]]:
    """使用 faster-whisper 转录音频文件。

    Args:
        audio_path: 音频文件路径。
        model_size: 模型大小或路径。如果 model_dir 指定，则使用 model_dir 作为本地路径。
        device: 计算设备（cuda/cpu）。
        compute_type: 精度类型（int8_float16/float16/int8）。
        language: 语言代码，指定可加速。
        model_dir: 本地模型目录路径。如果指定，直接使用此路径加载模型而无需下载。

    Returns:
        字幕片段列表：[{"from": float, "to": float, "content": str}, ...]。
    """
    if not is_whisper_available():
        raise ImportError(
            "faster-whisper 未安装。请运行: pip install faster-whisper"
        )

    from faster_whisper import WhisperModel

    # 仅从本地路径加载模型，不通过 HF Hub 下载
    if not model_dir:
        raise ValueError(
            "RESEARCH_OS_WHISPER_MODEL_DIR 必须配置为本地 Whisper 模型路径。"
            "请将模型文件预先下载到本地目录（如 faster-whisper-small），"
            "并在 .env 中设置 RESEARCH_OS_WHISPER_MODEL_DIR=<路径>。"
        )
    model_path = model_dir
    logger.info(
        "Loading WhisperModel: path=%s size=%s device=%s compute=%s",
        model_path, model_size, device, compute_type,
    )
    model = WhisperModel(model_path, device=device, compute_type=compute_type)

    if job_id:
        from research_os.services.pipeline import write_job_log
        write_job_log(
            job_id,
            f"Whisper model loaded: path={model_path} size={model_size} "
            f"device={device} compute={compute_type}",
        )

    segments, info = model.transcribe(str(audio_path), language=language)

    logger.info(
        "Detected language: %s (prob=%.2f), duration=%.1fs",
        info.language, info.language_probability, info.duration,
    )

    if job_id:
        from research_os.services.pipeline import write_job_log
        write_job_log(
            job_id,
            f"Transcription started: language={info.language} "
            f"(prob={info.language_probability:.2f}) duration={info.duration:.1f}s",
        )

    result: list[dict[str, Any]] = []
    for i, segment in enumerate(segments):
        result.append({
            "from": segment.start,
            "to": segment.end,
            "content": segment.text.strip(),
        })
        if job_id and (i + 1) % progress_interval == 0:
            from research_os.services.pipeline import write_job_log
            write_job_log(
                job_id,
                f"Transcription progress: {i + 1} segments, "
                f"last at {segment.end:.1f}s",
            )

    if job_id:
        from research_os.services.pipeline import write_job_log
        write_job_log(
            job_id,
            f"Transcription complete: {len(result)} segments, "
            f"language={info.language} (prob={info.language_probability:.2f})",
        )

    return result
