"""PipelineJob 模型 —— 处理流水线任务记录和 DB-backed 任务队列。"""

import enum
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, Enum, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from research_os.models.base import Base, new_uuid, utcnow

if TYPE_CHECKING:
    from research_os.models.source import Source


class JobType(str, enum.Enum):
    DOWNLOAD = "download"
    EXTRACT_AUDIO = "extract_audio"
    FETCH_SUBTITLE = "fetch_subtitle"
    TRANSCRIBE = "transcribe"
    SUMMARIZE = "summarize"
    PARSE = "parse"
    CLEAN = "clean"
    CHUNK = "chunk"
    EMBED = "embed"
    CLUSTER = "cluster"
    SYNC_OBSIDIAN = "sync_obsidian"
    FETCH = "fetch"
    FETCH_XHS = "fetch_xhs"
    OCR_XHS = "ocr_xhs"
    MERGE_XHS = "merge_xhs"


class JobStatus(str, enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    RETRYING = "retrying"
    SKIPPED = "skipped"


class PipelineJob(Base):
    __tablename__ = "pipeline_jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_uuid)
    source_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("sources.id"), nullable=False, index=True
    )
    job_type: Mapped[JobType] = mapped_column(Enum(JobType), nullable=False)
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus), default=JobStatus.PENDING, nullable=False, index=True
    )
    priority: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    run_after: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), default=utcnow)

    # 乐观锁字段
    locked_by: Mapped[Optional[str]] = mapped_column(String(64))
    locked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    # 执行时间
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    # 结果
    error_message: Mapped[Optional[str]] = mapped_column(Text)
    input_refs: Mapped[Optional[dict]] = mapped_column(JSON)
    output_refs: Mapped[Optional[dict]] = mapped_column(JSON)
    log_path: Mapped[Optional[str]] = mapped_column(String(1024))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    # 关系
    source: Mapped["Source"] = relationship("Source", back_populates="pipeline_jobs")

    @property
    def duration(self) -> Optional[float]:
        """返回执行耗时（秒）。"""
        if self.started_at and self.finished_at:
            return (self.finished_at - self.started_at).total_seconds()
        return None

    def __repr__(self) -> str:
        return f"<PipelineJob id={self.id} type={self.job_type} status={self.status}>"
