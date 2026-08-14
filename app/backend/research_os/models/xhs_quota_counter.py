"""小红书主站请求配额计数器 —— 按时间窗口记录请求次数。

窗口键格式：`hour:YYYY-MM-DDTHH` 或 `day:YYYY-MM-DD`。
窗口键即主键，跨进程/重启持久，供 Governor 判断是否达到配额。
"""

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from research_os.models.base import Base


class XhsQuotaCounter(Base):
    __tablename__ = "xhs_quota_counter"

    window_key: Mapped[str] = mapped_column(String(32), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
