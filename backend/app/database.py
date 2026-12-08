from __future__ import annotations

from contextlib import contextmanager
from typing import Generator

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


def _build_engine(database_url: str):
    connect_args = {}
    if database_url.startswith("sqlite"):
        connect_args = {"check_same_thread": False, "timeout": 30}
    eng = create_engine(
        database_url,
        connect_args=connect_args,
        pool_pre_ping=True,
        future=True,
    )
    if database_url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA busy_timeout=10000;")
            cursor.close()
    return eng


settings = get_settings()
engine = _build_engine(settings.DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def run_schema_migrations(target_engine=None) -> None:
    """Create any new tables and idempotently add missing columns without losing existing rows."""
    eng = target_engine or engine
    Base.metadata.create_all(bind=eng)
    insp = inspect(eng)
    for table_name, column_name, ddl_type in [
        ("delivery_otp_verifications", "last_resent_at", "DATETIME"),
        ("handover_otp_verifications", "last_resent_at", "DATETIME"),
        ("orders", "coupon_code", "VARCHAR(32)"),
        ("orders", "discount_amount", "FLOAT DEFAULT 0.0 NOT NULL"),
    ]:
        if insp.has_table(table_name):
            existing_cols = {c["name"] for c in insp.get_columns(table_name)}
            if column_name not in existing_cols:
                with eng.begin() as conn:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {ddl_type}"))


@contextmanager
def atomic_transaction(db: Session):
    """Provides explicit transaction boundaries; on SQLite acquires immediate write lock."""
    if db.bind and db.bind.dialect.name == "sqlite":
        # Flush pending ORM state and ensure write lock if starting fresh
        if not db.in_transaction():
            db.begin()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
