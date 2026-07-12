"""Topic 模型 —— 聚类发现的主题分组。"""

import enum
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Enum, ForeignKey, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from research_os.models.base import Base, TimestampMixin, new_uuid

if TYPE_CHECKING:
    from research_os.models.collection import Collection
    from research_os.models.document import Document
    from research_os.models.study_session import StudySession


class TopicStatus(str, enum.Enum):
    CANDIDATE = "candidate"
    ACCEPTED = "accepted"
    IGNORED = "ignored"


class Topic(Base, TimestampMixin):
    __tablename__ = "topics"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_uuid)
    collection_id: Mapped[Optional[str]] = mapped_column(
        String(32), ForeignKey("collections.id"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[TopicStatus] = mapped_column(
        Enum(TopicStatus), default=TopicStatus.CANDIDATE, nullable=False, index=True
    )
    merged_into: Mapped[Optional[str]] = mapped_column(
        String(32), ForeignKey("topics.id"), nullable=True
    )
    centroid_embedding: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)

    # 关系（默认 lazy="select"，API 中按需用 selectinload）
    collection: Mapped[Optional["Collection"]] = relationship(
        "Collection", lazy="selectin"
    )
    documents: Mapped[list["Document"]] = relationship(
        "Document",
        secondary="topic_documents",
        back_populates="topics",
        lazy="select",
    )
    merged_target: Mapped[Optional["Topic"]] = relationship(
        "Topic", remote_side="Topic.id", foreign_keys=[merged_into]
    )
    study_sessions: Mapped[list["StudySession"]] = relationship(
        "StudySession",
        secondary="study_session_topics",
        back_populates="topics",
        lazy="select",
    )

    def __repr__(self) -> str:
        return f"<Topic id={self.id} name={self.name!r} status={self.status}>"


class TopicDocument(Base, TimestampMixin):
    __tablename__ = "topic_documents"

    topic_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("topics.id"), primary_key=True
    )
    document_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("documents.id"), primary_key=True
    )

    __table_args__ = (
        UniqueConstraint("topic_id", "document_id", name="uq_topic_document"),
    )

    def __repr__(self) -> str:
        return f"<TopicDocument topic={self.topic_id} doc={self.document_id}>"
