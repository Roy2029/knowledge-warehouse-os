"""Document 模型 —— 可被阅读和处理的文本内容。"""

import enum
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Enum, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from research_os.models.base import Base, TimestampMixin, new_uuid

if TYPE_CHECKING:
    from research_os.models.asset import Asset
    from research_os.models.chunk import Chunk
    from research_os.models.source import Source
    from research_os.models.topic import Topic


class DocumentType(str, enum.Enum):
    ARTICLE_TEXT = "article_text"
    TRANSCRIPT = "transcript"
    PDF_TEXT = "pdf_text"
    MANUAL_NOTE = "manual_note"


class Document(Base, TimestampMixin):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_uuid)
    source_id: Mapped[str] = mapped_column(String(32), ForeignKey("sources.id"), nullable=False)
    asset_id: Mapped[Optional[str]] = mapped_column(
        String(32), ForeignKey("assets.id"), nullable=True
    )
    document_type: Mapped[DocumentType] = mapped_column(
        Enum(DocumentType), default=DocumentType.ARTICLE_TEXT, nullable=False
    )
    title: Mapped[Optional[str]] = mapped_column(String(512))
    content: Mapped[Optional[str]] = mapped_column(Text)
    language: Mapped[Optional[str]] = mapped_column(String(16))
    parser: Mapped[Optional[str]] = mapped_column(String(64))
    quality_score: Mapped[Optional[float]] = mapped_column(Float)
    doc_metadata: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # 关系
    source: Mapped["Source"] = relationship("Source", back_populates="documents")
    asset: Mapped[Optional["Asset"]] = relationship("Asset")
    chunks: Mapped[list["Chunk"]] = relationship(
        "Chunk", back_populates="document", lazy="selectin", order_by="Chunk.chunk_index"
    )
    topics: Mapped[list["Topic"]] = relationship(
        "Topic",
        secondary="topic_documents",
        back_populates="documents",
        lazy="select",
    )

    def __repr__(self) -> str:
        return f"<Document id={self.id} type={self.document_type} title={self.title!r}>"
