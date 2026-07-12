"""Asset 模型 —— 采集后的原始或半原始文件。"""

import enum
from typing import TYPE_CHECKING, Optional

from sqlalchemy import BigInteger, Enum, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from research_os.models.base import Base, TimestampMixin, new_uuid

if TYPE_CHECKING:
    from research_os.models.source import Source


class AssetType(str, enum.Enum):
    HTML = "html"
    PDF = "pdf"
    AUDIO = "audio"
    VIDEO = "video"
    IMAGE = "image"
    RAW_TEXT = "raw_text"


class Asset(Base, TimestampMixin):
    __tablename__ = "assets"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_uuid)
    source_id: Mapped[str] = mapped_column(String(32), ForeignKey("sources.id"), nullable=False)
    asset_type: Mapped[AssetType] = mapped_column(Enum(AssetType), nullable=False)
    storage_uri: Mapped[str] = mapped_column(String(1024), nullable=False)
    mime_type: Mapped[Optional[str]] = mapped_column(String(128))
    checksum: Mapped[Optional[str]] = mapped_column(String(64))
    size: Mapped[Optional[int]] = mapped_column(BigInteger)

    # 关系
    source: Mapped["Source"] = relationship("Source", back_populates="assets")

    def __repr__(self) -> str:
        return f"<Asset id={self.id} type={self.asset_type} uri={self.storage_uri!r}>"
