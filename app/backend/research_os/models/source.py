"""Source 模型 —— 资料来源入口。"""

import enum
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import Enum, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from research_os.models.base import Base, TimestampMixin, new_uuid

if TYPE_CHECKING:
    from research_os.models.asset import Asset
    from research_os.models.collection import Collection
    from research_os.models.document import Document
    from research_os.models.pipeline_job import PipelineJob


class SourceType(str, enum.Enum):
    ARTICLE = "article"
    VIDEO = "video"
    AUDIO = "audio"
    PDF = "pdf"
    NOTE = "note"
    XHS_NOTE = "xhs_note"


class SourceStatus(str, enum.Enum):
    NEW = "new"
    FETCHING = "fetching"
    FETCHED = "fetched"
    PARSING = "parsing"
    PARSED = "parsed"
    EXTRACTING_AUDIO = "extracting_audio"
    EXTRACTED_AUDIO = "extracted_audio"
    TRANSCRIBING = "transcribing"
    TRANSCRIBED = "transcribed"
    CHUNKING = "chunking"
    CHUNKED = "chunked"
    EMBEDDING = "embedding"
    INDEXED = "indexed"
    CLUSTERED = "clustered"
    READY = "ready"
    FAILED = "failed"


class Source(Base, TimestampMixin):
    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_uuid)
    type: Mapped[SourceType] = mapped_column(
        Enum(SourceType), default=SourceType.ARTICLE, nullable=False
    )
    url: Mapped[Optional[str]] = mapped_column(String(2048))
    title: Mapped[Optional[str]] = mapped_column(String(512))
    author: Mapped[Optional[str]] = mapped_column(String(255))
    platform: Mapped[Optional[str]] = mapped_column(String(64))
    collection_id: Mapped[Optional[str]] = mapped_column(
        String(32), ForeignKey("collections.id"), nullable=True
    )
    tags: Mapped[Optional[str]] = mapped_column(Text)  # JSON array string
    language: Mapped[Optional[str]] = mapped_column(String(16))
    bvid: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, default=None)
    status: Mapped[SourceStatus] = mapped_column(
        Enum(SourceStatus), default=SourceStatus.NEW, nullable=False
    )

    # 关系
    collection: Mapped[Optional["Collection"]] = relationship(
        "Collection", back_populates="sources"
    )
    assets: Mapped[List["Asset"]] = relationship(
        "Asset", back_populates="source", lazy="selectin", order_by="Asset.created_at"
    )
    documents: Mapped[List["Document"]] = relationship(
        "Document", back_populates="source", lazy="selectin", order_by="Document.created_at"
    )
    pipeline_jobs: Mapped[List["PipelineJob"]] = relationship(
        "PipelineJob", back_populates="source", lazy="selectin", order_by="PipelineJob.created_at"
    )

    def __repr__(self) -> str:
        return f"<Source id={self.id} title={self.title!r} status={self.status}>"
