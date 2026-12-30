"""
Tests for the health check endpoints.
"""

import pytest
from httpx import AsyncClient
from sqlalchemy import text

from src.database import engine


async def test_health_check(client: AsyncClient):
    """Test /health endpoint returns 200 and healthy status."""
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "version" in data
    assert "environment" in data


async def test_ready_when_migrated(api: AsyncClient):
    response = await api.get("/readyz")
    assert (response.status_code, response.json()) == (200, {"status": "ready"})


async def test_not_ready_while_migrations_are_pending(api: AsyncClient):
    async def set_revision(revision: str) -> None:
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE alembic_version SET version_num = :r"), {"r": revision})

    async with engine.connect() as conn:
        current = await conn.scalar(text("SELECT version_num FROM alembic_version"))
    await set_revision("0001")
    try:
        response = await api.get("/readyz")
        assert (response.status_code, response.json()) == (503, {"status": "migrations pending"})
    finally:
        await set_revision(current)


async def test_database_outage_fails_readiness_but_not_liveness(client: AsyncClient, monkeypatch: pytest.MonkeyPatch):
    async def unreachable() -> str:
        raise OSError("connection refused to db.internal")

    monkeypatch.setattr("src.common.health._database_revision", unreachable)
    response = await client.get("/readyz")
    assert (response.status_code, response.json()) == (503, {"status": "database unavailable"})
    assert (await client.get("/healthz")).status_code == 200
