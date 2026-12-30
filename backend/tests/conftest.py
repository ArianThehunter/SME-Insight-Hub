"""
Pytest fixtures and configuration for backend testing.

Integration tests need a real PostgreSQL. They fail, rather than skip, without one.
"""

import os
import tempfile
from collections.abc import AsyncGenerator, Awaitable, Callable
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url

# Set test environment variables before the application reads its settings
os.environ["ENVIRONMENT"] = "testing"
os.environ["JWT_SECRET_KEY"] = "test-jwt-secret-key-minimum-32-chars-length"
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp(prefix="sme-test-uploads-")
os.environ["DATABASE_URL"] = os.getenv(
    "DATABASE_URL", "postgresql+asyncpg://test_user:test_password@localhost:5432/test_db"
)

from alembic.config import Config

from alembic import command
from src.common.rate_limit import storage as rate_limit_storage
from src.database import Base, engine
from src.main import create_app

BACKEND_DIR = Path(__file__).resolve().parent.parent
app = create_app()

AuthHeaders = dict[str, str]
RegisterOrg = Callable[[str], Awaitable[AuthHeaders]]


@pytest_asyncio.fixture(scope="function")
async def client() -> AsyncGenerator[AsyncClient, None]:
    """Async HTTP client for testing API endpoints."""
    async with AsyncClient(
        # Report unhandled errors as the 500 a real caller would get
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://testserver",
    ) as ac:
        yield ac


@pytest.fixture(scope="session")
def alembic_config() -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return config


@pytest.fixture(scope="session")
def migrated_db(alembic_config: Config) -> None:
    """Build the schema from the real migrations, also proving they reverse cleanly."""
    db_name = make_url(os.environ["DATABASE_URL"]).database or ""
    if "test" not in db_name:
        pytest.exit(f"Refusing to wipe database '{db_name}': its name must contain 'test'", returncode=2)
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")


@pytest_asyncio.fixture
async def api(migrated_db: None, client: AsyncClient) -> AsyncGenerator[AsyncClient, None]:
    """HTTP client backed by an empty, fully migrated database."""
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} CASCADE"))
    rate_limit_storage.reset()
    yield client
    await engine.dispose()  # pooled connections belong to this test's event loop


@pytest_asyncio.fixture
async def register_org(api: AsyncClient) -> RegisterOrg:
    """Register an organization through the API and return its owner's auth headers."""

    async def _register(name: str) -> AuthHeaders:
        response = await api.post(
            "/api/v1/auth/register",
            json={
                "email": f"{name}@example.com",
                "password": "Passw0rdX",
                "full_name": "Test Owner",
                "organization_name": f"Org {name}",
            },
        )
        assert response.status_code == 201, response.text
        return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}

    return _register
