"""KnowledgeNote 模型 —— 从研究过程中抽取的原子知识单元。"""

import enum
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Enum, Float, ForeignKey, String, Text
from sqlalchemy.dialects.sqlite import JSON as SQLiteJSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from research_os.models.base import Base, TimestampMixin, new_uuid

if TYPE_CHECKING:
    from research_os.models.study_session import StudySession


class NoteStatus(str, enum.Enum):
    DRAFT = "draft"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    MERGED = "merged"


class KnowledgeNote(Base, TimestampMixin):
    __tablename__ = "knowledge_notes"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_uuid)
    study_session_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("study_sessions.id"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    claim: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    evidence_refs: Mapped[Optional[list]] = mapped_column(SQLiteJSON, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    status: Mapped[NoteStatus] = mapped_column(
        Enum(NoteStatus), default=NoteStatus.DRAFT, nullable=False, index=True
    )

    # 关联
    study_session: Mapped["StudySession"] = relationship(
        "StudySession", back_populates="notes"
    )

    def __repr__(self) -> str:
        return f"<KnowledgeNote id={self.id} title={self.title!r} status={self.status}>"
