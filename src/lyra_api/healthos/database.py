from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from lyra_api.config import Settings
from lyra_api.healthos.models import HealthOSBase


def healthos_database_url(settings: Settings) -> str:
    if settings.healthos_database_url:
        return settings.healthos_database_url
    path = settings.database_path.parent / "lyra-healthos.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{path.resolve().as_posix()}"


def create_healthos_engine(settings: Settings) -> Engine:
    url = healthos_database_url(settings)
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(
        url,
        future=True,
        pool_pre_ping=True,
        connect_args=connect_args,
    )


def initialize_healthos_database(settings: Settings) -> sessionmaker[Session]:
    if settings.healthos_database_url is None:
        Path(settings.database_path.parent).mkdir(parents=True, exist_ok=True)
    engine = create_healthos_engine(settings)
    HealthOSBase.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


@contextmanager
def session_scope(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    session = session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
