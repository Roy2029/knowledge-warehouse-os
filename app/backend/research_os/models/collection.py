"""Collection 模型 —— 用户人工主题筛选结果（如视频收藏夹）。"""

from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from research_os.models.base import Base, TimestampMixin, new_uuid

if TYPE_CHECKING:
    from research_os.models.source import Source
    from research_os.models.topic import Topic


class Collection(Base, TimestampMixin):
    __tablename__ = "collections"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    platform: Mapped[Optional[str]] = mapped_column(String(64))
    external_id: Mapped[Optional[str]] = mapped_column(String(255))
    description: Mapped[Optional[str]] = mapped_column(Text)
    parent_id: Mapped[Optional[str]] = mapped_column(
        String(32), ForeignKey("collections.id"), nullable=True
    )

    # 关系
    sources: Mapped[List["Source"]] = relationship(
        "Source", back_populates="collection", lazy="selectin"
    )
    children: Mapped[List["Collection"]] = relationship(
        "Collection", lazy="selectin", join_depth=2
    )
    topics: Mapped[List["Topic"]] = relationship(
        "Topic", back_populates="collection", lazy="selectin"
    )

    def __repr__(self) -> str:
        return f"<Collection id={self.id} name={self.name!r}>"
