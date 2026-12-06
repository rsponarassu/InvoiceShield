from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.models import Base


@lru_cache
def get_engine() -> Engine:
    database_url = get_settings().database_url
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    return create_engine(database_url, connect_args=connect_args, future=True)


def init_database() -> None:
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    if engine.dialect.name == "sqlite":
        columns = {column["name"] for column in inspect(engine).get_columns("audit_events")}
        with engine.begin() as connection:
            if "created_at" not in columns:
                connection.execute(text("ALTER TABLE audit_events ADD COLUMN created_at DATETIME"))
            if "batch_id" not in columns:
                connection.execute(text("ALTER TABLE audit_events ADD COLUMN batch_id VARCHAR(36)"))
            if "payload" not in columns:
                connection.execute(text("ALTER TABLE audit_events ADD COLUMN payload TEXT"))
            connection.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_audit_events_batch_id ON audit_events (batch_id)"
                )
            )


def get_db_session() -> Generator[Session, None, None]:
    factory = sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)
    with factory() as session:
        yield session
