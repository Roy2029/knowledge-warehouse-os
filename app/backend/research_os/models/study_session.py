"""StudySession 模型 —— 专题学习与研究项目。"""

import enum
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Enum, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.sqlite import JSON as SQLiteJSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from research_os.models.base import Base, TimestampMixin, new_uuid

if TYPE_CHECKING:
    from research_os.models.document import Document
    from research_os.models.knowledge_note import KnowledgeNote
    from research_os.models.topic import Topic


class SessionStatus(str, enum.Enum):
    PLANNING = "planning"
    ACTIVE = "active"
    SYNTHESIZING = "synthesizing"
    COMPLETED = "completed"
    ARCHIVED = "archived"


# 合法状态转换
_VALID_TRANSITIONS: dict[SessionStatus, set[SessionStatus]] = {
    SessionStatus.PLANNING: {SessionStatus.ACTIVE, SessionStatus.ARCHIVED},
    SessionStatus.ACTIVE: {SessionStatus.SYNTHESIZING, SessionStatus.COMPLETED, SessionStatus.ARCHIVED},
    SessionStatus.SYNTHESIZING: {SessionStatus.COMPLETED, SessionStatus.ACTIVE, SessionStatus.ARCHIVED},
    SessionStatus.COMPLETED: {SessionStatus.ARCHIVED},
    SessionStatus.ARCHIVED: set(),
}


def is_valid_transition(from_status: str, to_status: str) -> bool:
    """检查 StudySession 状态转换是否合法。"""
    try:
        from_enum = SessionStatus(from_status)
        to_enum = SessionStatus(to_status)
    except ValueError:
        return False
    return to_enum in _VALID_TRANSITIONS.get(from_enum, set())


class StudySession(Base, TimestampMixin):
    __tablename__ = "study_sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    goal: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[SessionStatus] = mapped_column(
        Enum(SessionStatus), default=SessionStatus.PLANNING, nullable=False, index=True
    )
    reading_map: Mapped[Optional[dict]] = mapped_column(SQLiteJSON, nullable=True)
    synthesis: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    completed_at: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)

    # 关联
    topics: Mapped[list["Topic"]] = relationship(
        "Topic",
        secondary="study_session_topics",
        back_populates="study_sessions",
        lazy="selectin",
    )
    documents: Mapped[list["Document"]] = relationship(
        "Document",
        secondary="study_session_documents",
        lazy="selectin",
    )
    notes: Mapped[list["KnowledgeNote"]] = relationship(
        "KnowledgeNote",
        back_populates="study_session",
        lazy="selectin",
        order_by="KnowledgeNote.created_at",
    )

    def __repr__(self) -> str:
        return f"<StudySession id={self.id} name={self.name!r} status={self.status}>"


class StudySessionTopic(Base, TimestampMixin):
    """StudySession ↔ Topic 关联表。"""

    __tablename__ = "study_session_topics"

    study_session_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("study_sessions.id"), primary_key=True
    )
    topic_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("topics.id"), primary_key=True
    )

    __table_args__ = (
        UniqueConstraint("study_session_id", "topic_id", name="uq_session_topic"),
    )

    def __repr__(self) -> str:
        return f"<StudySessionTopic session={self.study_session_id} topic={self.topic_id}>"


class StudySessionDocument(Base, TimestampMixin):
    """StudySession ↔ Document 直接关联表。"""

    __tablename__ = "study_session_documents"

    study_session_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("study_sessions.id"), primary_key=True
    )
    document_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("documents.id"), primary_key=True
    )

    __table_args__ = (
        UniqueConstraint("study_session_id", "document_id", name="uq_session_document"),
    )

    def __repr__(self) -> str:
        return f"<StudySessionDocument session={self.study_session_id} doc={self.document_id}>"
