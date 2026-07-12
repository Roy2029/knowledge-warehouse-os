"""WikiPage 模型 —— Agent 长期记忆层的知识实体页面。"""

from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, String, Text
from sqlalchemy.dialects.sqlite import JSON as SQLiteJSON
from sqlalchemy.orm import Mapped, mapped_column

from research_os.models.base import Base, TimestampMixin, new_uuid

if TYPE_CHECKING:
    pass


class WikiPage(Base, TimestampMixin):
    __tablename__ = "wiki_pages"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_uuid)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    slug: Mapped[str] = mapped_column(String(256), unique=True, nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(64), default="Concepts", nullable=False, index=True)
    aliases: Mapped[Optional[list]] = mapped_column(SQLiteJSON, nullable=True)
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    body: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    related_pages: Mapped[Optional[list]] = mapped_column(SQLiteJSON, nullable=True)
    source_refs: Mapped[Optional[list]] = mapped_column(SQLiteJSON, nullable=True)
    knowledge_note_ids: Mapped[Optional[list]] = mapped_column(SQLiteJSON, nullable=True)
    obsidian_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    last_synced_at: Mapped[Optional[str]] = mapped_column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:
        return f"<WikiPage id={self.id} title={self.title!r} category={self.category}>"
