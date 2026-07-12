"""SQLAlchemy 声明式基类和数据库连接管理。"""

import uuid
from datetime import datetime, timezone
from typing import AsyncGenerator

from sqlalchemy import DateTime, String, create_engine, event, func
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from research_os.config import settings


def utcnow() -> datetime:
    """返回 UTC 时间，便于 SQLite/PostgreSQL 通用。"""
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    """生成 UUID 字符串主键。"""
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    """为模型提供 created_at / updated_at 时间戳。"""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )


# 异步引擎和 session factory
async_engine = create_async_engine(
    settings.database_url,
    echo=False,
    future=True,
    connect_args={"check_same_thread": False, "timeout": 30},
)


@event.listens_for(async_engine.sync_engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):
    """启用 WAL 模式，允许读写并发，降低锁冲突。"""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.close()

async_session_factory = async_sessionmaker(
    async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI 依赖注入：获取数据库 session。"""
    async with async_session_factory() as session:
        try:
            yield session
        finally:
            await session.close()


# 同步引擎（Alembic 使用）
sync_engine = create_engine(
    settings.sync_database_url,
    echo=False,
    connect_args={"check_same_thread": False, "timeout": 30},
)


def init_db() -> None:
    """创建全部表（开发用，生产用 Alembic）。"""
    Base.metadata.create_all(sync_engine)
