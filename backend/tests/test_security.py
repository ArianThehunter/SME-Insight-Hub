"""
Security tests: secrets, rate limits, untrusted files, and stolen refresh tokens.
"""

import asyncio
import io
import zipfile

import openpyxl
import pytest
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy import select

from src.auth.models import AuditLog
from src.config import Settings, get_settings
from src.database import async_session_factory
from src.main import app
from tests.conftest import AuthHeaders, RegisterOrg

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
LOGIN = {"email": "a@example.com", "password": "Passw0rdX"}


async def send_file(api: AsyncClient, headers: AuthHeaders, path: str, name: str, content: bytes, mime: str):
    return await api.post(f"/api/v1/documents{path}", headers=headers, files={"file": (name, content, mime)})


def xlsx(*rows: list) -> bytes:
    workbook = openpyxl.Workbook()
    for row in rows:
        workbook.worksheets[0].append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


# ── JWT secret ────────────────────────────────────────────────────
@pytest.mark.parametrize("environment", ["production", "staging", "prod"])
@pytest.mark.parametrize(
    "secret",
    [
        "change-this-in-production-use-a-long-random-string",
        "dev-secret-key-change-in-production",
        "dev-secret-key-change-in-production-use-openssl-rand-hex-32",
        "short-secret",
    ],
)
def test_public_or_short_jwt_secret_is_refused(environment: str, secret: str):
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, ENVIRONMENT=environment, JWT_SECRET_KEY=secret, DATABASE_URL="db-password")
    assert "JWT_SECRET_KEY must be" in str(error.value)
    assert secret not in str(error.value)
    assert "db-password" not in str(error.value)


def test_private_jwt_secret_and_local_development_are_accepted():
    Settings(_env_file=None, ENVIRONMENT="production", JWT_SECRET_KEY="k" * 32)
    Settings(_env_file=None, ENVIRONMENT="development", JWT_SECRET_KEY="dev-secret-key-change-in-production")


# ── Rate limits ───────────────────────────────────────────────────
async def test_login_attempts_are_limited(api: AsyncClient):
    body = {"email": "a@example.com", "password": "Wrongpass1"}
    origin = {"Origin": "http://localhost:5173"}
    responses = [await api.post("/api/v1/auth/login", json=body, headers=origin) for _ in range(11)]
    assert [r.status_code for r in responses] == [401] * 10 + [429]
    assert "Too many requests" in responses[-1].json()["message"]
    assert 1 <= int(responses[-1].headers["Retry-After"]) <= 60
    # Without this header a browser hides the response from the frontend
    assert responses[-1].headers["access-control-allow-origin"] == origin["Origin"]


async def test_overall_limit_is_shared_across_endpoints_but_exempts_health(api: AsyncClient):
    paths = ["/api/v1/auth/me", "/api/v1/sales/customers"]
    statuses = [(await api.get(paths[n % 2])).status_code for n in range(101)]
    assert statuses == [401] * 100 + [429]
    for path in ("/health", "/healthz", "/readyz"):
        assert (await api.get(path)).status_code == 200, path


# ── File contents ─────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("name", "mime"),
    [
        ("x.png", "image/png"),
        ("x.jpg", "image/jpeg"),
        ("x.pdf", "application/pdf"),
        ("x.xlsx", XLSX),
        ("x.xls", "application/vnd.ms-excel"),
    ],
)
async def test_mislabelled_upload_is_rejected(api: AsyncClient, register_org: RegisterOrg, name: str, mime: str):
    headers = await register_org("a")
    response = await send_file(api, headers, "/upload", name, b"<script>alert(1)</script>", mime)
    assert response.status_code == 415
    assert (await api.get("/api/v1/documents/", headers=headers)).json()["data"] == []


@pytest.mark.parametrize("content", [b"name\x00\n", b"\xff\xfe\xfa"])
async def test_binary_labelled_as_csv_is_rejected(api: AsyncClient, register_org: RegisterOrg, content: bytes):
    headers = await register_org("a")
    assert (await send_file(api, headers, "/import/customers", "x.csv", content, "text/csv")).status_code == 415


async def test_genuine_files_are_accepted(api: AsyncClient, register_org: RegisterOrg):
    headers = await register_org("a")
    bengali_csv = "name,city\nরহমান টেক্সটাইলস,ঢাকা\n".encode("utf-8-sig")
    for name, content, mime in [
        ("a.pdf", b"%PDF-1.7\n", "application/pdf"),
        ("a.png", b"\x89PNG\r\n\x1a\n", "image/png"),
        ("a.jpg", b"\xff\xd8\xff\xe0", "image/jpeg"),
        ("a.xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "application/vnd.ms-excel"),
        ("a.csv", bengali_csv, "text/csv"),
        ("a.xlsx", xlsx(["name"], ["X"]), XLSX),
    ]:
        response = await send_file(api, headers, "/upload", name, content, mime)
        assert response.status_code == 201, (name, response.text)

    for name, content, mime in [
        ("a.csv", bengali_csv, "text/csv"),
        ("a.csv", bengali_csv, "application/vnd.ms-excel"),  # Windows with Excel installed
        ("a.xlsx", xlsx(["name", "city"], ["রহমান টেক্সটাইলস", "ঢাকা"], [None, None]), XLSX),
    ]:
        response = await send_file(api, headers, "/import/customers", name, content, mime)
        assert response.status_code == 200, (name, response.text)
        assert response.json()["data"]["rows_inserted"] == 1

    customers = (await api.get("/api/v1/sales/customers", headers=headers)).json()["data"]["items"]
    assert [c["name"] for c in customers] == ["রহমান টেক্সটাইলস"] * 3


# ── File sizes ────────────────────────────────────────────────────
@pytest.mark.parametrize("path", ["/upload", "/import/customers"])
async def test_file_over_the_limit_is_rejected(
    api: AsyncClient, register_org: RegisterOrg, monkeypatch: pytest.MonkeyPatch, path: str
):
    monkeypatch.setattr("src.documents.router.MAX_UPLOAD_BYTES", 1024)
    headers = await register_org("a")
    assert (await send_file(api, headers, path, "a.csv", b"name\n" + b"x" * 1024, "text/csv")).status_code == 413


async def test_body_is_refused_before_it_is_fully_received():
    """Covers a declared size, and a chunked body that declares nothing."""
    limit = (get_settings().MAX_UPLOAD_SIZE_MB + 1) * 1024 * 1024
    chunk = b"x" * (1024 * 1024)

    async def post(extra_headers: list[tuple[bytes, bytes]]) -> tuple[int, int]:
        received, status = 0, 0

        async def receive() -> dict:
            nonlocal received
            received += len(chunk)
            assert received <= limit + len(chunk), "kept reading past the limit"
            return {"type": "http.request", "body": chunk, "more_body": True}

        async def send(message: dict) -> None:
            nonlocal status
            status = message.get("status", status)

        scope = {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http",
            "path": "/api/v1/auth/login", "raw_path": b"/api/v1/auth/login", "query_string": b"",
            "root_path": "", "client": ("10.0.0.9", 1), "server": ("t", 80),
            "headers": [(b"host", b"t"), (b"content-type", b"application/json"), *extra_headers],
        }
        await app(scope, receive, send)
        return status, received

    assert await post([(b"content-length", str(limit + 1).encode())]) == (413, 0)
    assert await post([]) == (413, limit + len(chunk))


async def test_import_row_limit(api: AsyncClient, register_org: RegisterOrg, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_settings(), "MAX_IMPORT_ROWS", 2)
    headers = await register_org("a")
    for rows, expected in ((2, 200), (3, 413)):
        csv_file = b"name\n" + b"X\n" * rows
        assert (await send_file(api, headers, "/import/customers", "a.csv", csv_file, "text/csv")).status_code == expected
        sheet = xlsx(["name"], *[["X"]] * rows)
        assert (await send_file(api, headers, "/import/customers", "a.xlsx", sheet, XLSX)).status_code == expected


async def test_xlsx_decompression_bomb_is_rejected(api: AsyncClient, register_org: RegisterOrg):
    headers = await register_org("a")
    buffer = io.BytesIO(xlsx(["name"]))
    with zipfile.ZipFile(buffer, "a", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/bomb.xml", b"0" * (101 * 1024 * 1024))
    assert len(buffer.getvalue()) < 1024 * 1024
    response = await send_file(api, headers, "/import/customers", "a.xlsx", buffer.getvalue(), XLSX)
    assert response.status_code == 413


async def test_rejected_import_does_not_leak_sql(api: AsyncClient, register_org: RegisterOrg):
    headers = await register_org("a")
    response = await send_file(api, headers, "/import/customers", "a.csv", b"name\n" + b"x" * 300, "text/csv")
    assert response.status_code == 400
    assert "INSERT" not in response.text


# ── Templates ─────────────────────────────────────────────────────
async def test_template_requires_an_authorization_header(api: AsyncClient, register_org: RegisterOrg):
    headers = await register_org("a")
    token = headers["Authorization"].removeprefix("Bearer ")
    path = "/api/v1/documents/templates/customers"
    assert (await api.get(path)).status_code == 401
    assert (await api.get(path, params={"token": token})).status_code == 401
    assert (await api.get(path, headers=headers)).status_code == 200


# ── Refresh-token reuse ───────────────────────────────────────────
async def login(api: AsyncClient) -> str:
    return (await api.post("/api/v1/auth/login", json=LOGIN)).json()["data"]["refresh_token"]


async def refresh(api: AsyncClient, token: str) -> tuple[int, str]:
    response = await api.post("/api/v1/auth/refresh", json={"refresh_token": token})
    return response.status_code, (response.json().get("data") or {}).get("refresh_token", "")


async def test_reused_refresh_token_ends_only_that_login(api: AsyncClient, register_org: RegisterOrg):
    await register_org("a")
    stolen, other_device = await login(api), await login(api)
    status, newest = await refresh(api, stolen)
    assert status == 200

    assert (await refresh(api, stolen))[0] == 401
    assert (await refresh(api, newest))[0] == 401
    assert (await refresh(api, other_device))[0] == 200

    async with async_session_factory() as db:
        events = await db.scalars(select(AuditLog).where(AuditLog.action == "refresh_token_reuse"))
        assert len(events.all()) == 1


async def test_simultaneous_refreshes_cannot_both_keep_a_session(api: AsyncClient, register_org: RegisterOrg):
    await register_org("a")
    token = await login(api)
    results = await asyncio.gather(*(refresh(api, token) for _ in range(4)))
    assert sorted(status for status, _ in results) == [200, 401, 401, 401]
    survivor = next(new for status, new in results if status == 200)
    assert (await refresh(api, survivor))[0] == 401


async def test_revoke_ends_one_login_and_reveals_nothing(api: AsyncClient, register_org: RegisterOrg):
    await register_org("a")
    this_device, other_device = await login(api), await login(api)
    _, newest = await refresh(api, this_device)

    # An older token from the same login works too: a refresh may be in flight during sign-out
    for token in (this_device, "not-a-token"):
        response = await api.post("/api/v1/auth/revoke", json={"refresh_token": token})
        assert (response.status_code, response.json()["message"]) == (200, "Signed out")

    assert (await refresh(api, newest))[0] == 401
    assert (await refresh(api, other_device))[0] == 200
    async with async_session_factory() as db:  # signing out is not an attack
        events = await db.scalars(select(AuditLog).where(AuditLog.action == "refresh_token_reuse"))
        assert events.all() == []
