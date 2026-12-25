"""Tầng kết nối SQLite Async (SQLAlchemy 2.0 + aiosqlite) với WAL và foreign_keys=ON."""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator, Optional

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from config.settings import ROOT_DIR
from src.database.orm_models import Base

DEFAULT_DB_PATH: Path = ROOT_DIR / "data" / "sd_bot.db"


def build_sqlite_url(db_path: Optional[Path] = None) -> str:
    """Chuyển đường dẫn file SQLite sang URL sqlite+aiosqlite và tạo thư mục cha."""
    target_path = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
    target_path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite+aiosqlite:///{target_path.as_posix()}"


def _configure_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    """Bật WAL, busy_timeout, foreign_keys và synchronous=NORMAL trên mọi kết nối."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA busy_timeout=5000;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
    finally:
        cursor.close()


def create_async_db_engine(
    db_url: Optional[str] = None,
    *,
    db_path: Optional[Path] = None,
    echo: bool = False,
) -> AsyncEngine:
    """Khởi tạo AsyncEngine SQLite và gắn listener PRAGMA trên mọi kết nối."""
    resolved_url = db_url if db_url is not None else build_sqlite_url(db_path)
    engine = create_async_engine(resolved_url, echo=echo)
    if resolved_url.startswith("sqlite"):
        event.listen(engine.sync_engine, "connect", _configure_sqlite_pragmas)
    return engine


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Tạo async_sessionmaker với expire_on_commit=False."""
    return async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )


async def init_db(engine: AsyncEngine) -> None:
    """Khởi tạo toàn bộ bảng ORM nếu chưa tồn tại."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


@asynccontextmanager
async def session_scope(
    factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    """Mở session ngắn hạn: tự commit khi thoát sạch, rollback khi có ngoại lệ."""
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
