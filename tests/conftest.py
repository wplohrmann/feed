"""Shared pytest fixtures."""
from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api import config as _config_mod
from api import db as _db_mod
from api.db import Base


@pytest.fixture(autouse=True)
def reset_settings_cache(monkeypatch):
    monkeypatch.setenv("FEED_PASSWORD", "test")
    monkeypatch.setenv("FEED_DB_PATH", "/tmp/feed-tests.db")
    _config_mod._settings = None
    yield
    _config_mod._settings = None


@pytest.fixture
def test_engine() -> Iterator:
    """Per-test in-memory SQLite engine, with all tables created and the
    global api.db engine/SessionLocal swapped to point at it."""
    engine = create_engine(
        "sqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)

    old_engine = _db_mod.engine
    old_session = _db_mod.SessionLocal
    _db_mod.engine = engine
    _db_mod.SessionLocal = SessionLocal
    try:
        yield engine
    finally:
        _db_mod.engine = old_engine
        _db_mod.SessionLocal = old_session
        engine.dispose()


@pytest.fixture
def db_session(test_engine) -> Iterator:
    """A SQLAlchemy session bound to the swapped global engine. Useful for
    test setup. The API routes get their own session via get_db()."""
    session = _db_mod.SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client(test_engine) -> Iterator[TestClient]:
    from api.main import create_app

    app = create_app()
    with TestClient(app) as c:
        yield c


@pytest.fixture
def auth():
    return ("u", "test")
