"""Smoke test for the FastAPI app + basic auth."""
from __future__ import annotations

from fastapi.testclient import TestClient

from api.main import create_app


def test_health_requires_auth(monkeypatch):
    monkeypatch.setenv("FEED_PASSWORD", "secret")
    # Re-init settings since they're cached.
    from api import config
    config._settings = None

    app = create_app()
    client = TestClient(app)

    res = client.get("/health")
    assert res.status_code == 401

    res = client.get("/health", auth=("u", "secret"))
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}

    res = client.get("/health", auth=("u", "wrong"))
    assert res.status_code == 401
