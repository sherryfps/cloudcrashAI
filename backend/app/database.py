"""SQLite engine. Foreign keys are enabled on every connection."""

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.config import database_url
from app.db_models import Base

_engine = None
SessionLocal = None


def get_engine():
    global _engine, SessionLocal
    if _engine is None:
        _engine = create_engine(database_url(), connect_args={"check_same_thread": False, "timeout": 30})

        @event.listens_for(_engine, "connect")
        def _enable_foreign_keys(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=30000")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

        SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False)
    return _engine


def init_db() -> None:
    Base.metadata.create_all(get_engine())


def open_db():
    get_engine()
    return SessionLocal()


def db_session():
    session = open_db()
    try:
        yield session
    finally:
        session.close()
