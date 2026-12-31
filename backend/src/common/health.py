"""
Liveness and readiness checks for container orchestration.
"""

import asyncio
import logging
from functools import lru_cache
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import APIRouter, status
from fastapi.responses import JSONResponse
from sqlalchemy import text

from src.database import engine

logger = logging.getLogger("sme_insight_hub")
router = APIRouter(tags=["Health"])

BACKEND_DIR = Path(__file__).resolve().parents[2]
READY_TIMEOUT_SECONDS = 3


@lru_cache
def expected_revision() -> str | None:
    """The newest migration shipped with this code."""
    config = Config()
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return ScriptDirectory.from_config(config).get_current_head()


async def _database_revision() -> str | None:
    async with engine.connect() as conn:
        return await conn.scalar(text("SELECT version_num FROM alembic_version"))


@router.get("/healthz", summary="Is the process running?")
async def healthz() -> dict[str, str]:
    """Does not touch the database, so a database outage does not restart healthy containers."""
    return {"status": "ok"}


@router.get("/readyz", summary="Can this instance serve requests?")
async def readyz() -> JSONResponse:
    """Ready when the database answers and has the migrations this code expects."""
    try:
        revision = await asyncio.wait_for(_database_revision(), READY_TIMEOUT_SECONDS)
    except Exception as exc:
        # The reason is logged, not returned: this endpoint is public
        logger.warning("Not ready: database check failed (%s)", type(exc).__name__)
        return JSONResponse({"status": "database unavailable"}, status.HTTP_503_SERVICE_UNAVAILABLE)
    if revision != expected_revision():
        logger.warning("Not ready: database is at revision %s, code expects %s", revision, expected_revision())
        return JSONResponse({"status": "migrations pending"}, status.HTTP_503_SERVICE_UNAVAILABLE)
    return JSONResponse({"status": "ready"})
