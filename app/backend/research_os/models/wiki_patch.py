"""WikiPatch 模型 —— Agent 生成的待审核 Wiki 变更建议。"""

import enum
from typing import Optional

from sqlalchemy import DateTime, Enum, Float, ForeignKey, String, Text
from sqlalchemy.dialects.sqlite import JSON as SQLiteJSON
from sqlalchemy.orm import Mapped, mapped_column

from research_os.models.base import Base, TimestampMixin, new_uuid


class PatchOperation(str, enum.Enum):
    CREATE = "create"
    UPDATE = "update"
    LINK = "link"


class PatchStatus(str, enum.Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class WikiPatch(Base, TimestampMixin):
    __tablename__ = "wiki_patches"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_uuid)
    target_page_id: Mapped[Optional[str]] = mapped_column(
        String(32), ForeignKey("wiki_pages.id", ondelete="SET NULL"), nullable=True, index=True
    )
    target_page_title: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    operation: Mapped[PatchOperation] = mapped_column(
        Enum(PatchOperation), nullable=False, index=True
    )
    proposed_changes: Mapped[Optional[dict]] = mapped_column(SQLiteJSON, nullable=True)
    evidence_refs: Mapped[Optional[list]] = mapped_column(SQLiteJSON, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    source_session_id: Mapped[Optional[str]] = mapped_column(
        String(32), ForeignKey("study_sessions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    status: Mapped[PatchStatus] = mapped_column(
        Enum(PatchStatus), default=PatchStatus.PENDING, nullable=False, index=True
    )
    reviewed_at: Mapped[Optional[str]] = mapped_column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:
        return f"<WikiPatch id={self.id} op={self.operation} status={self.status}>"
