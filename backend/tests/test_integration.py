"""
Integration tests: real HTTP requests against a real, migrated PostgreSQL.
"""

import asyncio

import pytest
from alembic.config import Config
from httpx import AsyncClient

from alembic import command
from tests.conftest import AuthHeaders, RegisterOrg

INVOICE = {"issue_date": "2026-01-01", "due_date": "2026-02-01", "subtotal": "100", "tax_amount": "15"}


async def create(api: AsyncClient, headers: AuthHeaders, path: str, body: dict) -> dict:
    response = await api.post(f"/api/v1{path}", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()["data"]


async def create_customer(api: AsyncClient, headers: AuthHeaders) -> str:
    return (await create(api, headers, "/sales/customers", {"name": "রহমান টেক্সটাইলস"}))["id"]


async def create_product(api: AsyncClient, headers: AuthHeaders) -> str:
    body = {"name": "Cotton", "sku": "FAB-1", "price": "250", "cost": "180"}
    return (await create(api, headers, "/sales/products", body))["id"]


def order_body(customer_id: str, *product_ids: str) -> dict:
    return {
        "customer_id": customer_id,
        "order_date": "2026-01-01",
        "items": [{"product_id": p, "quantity": 2, "unit_price": "250", "discount": "50"} for p in product_ids],
    }


# ── Migrations ────────────────────────────────────────────────────
def test_migrations_match_models(migrated_db: None, alembic_config: Config):
    """Fails when a model changes without a matching migration."""
    command.check(alembic_config)


# ── Auth ──────────────────────────────────────────────────────────
async def test_register_login_refresh_logout(api: AsyncClient, register_org: RegisterOrg):
    headers = await register_org("a")
    me = await api.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["data"]["organization"]["name"] == "Org a"

    login = await api.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "Passw0rdX"})
    assert login.status_code == 200
    old = {"refresh_token": login.json()["data"]["refresh_token"]}

    refreshed = await api.post("/api/v1/auth/refresh", json=old)
    assert refreshed.status_code == 200
    assert (await api.post("/api/v1/auth/refresh", json=old)).status_code == 401

    assert (await api.post("/api/v1/auth/logout", headers=headers)).status_code == 200
    current = {"refresh_token": refreshed.json()["data"]["refresh_token"]}
    assert (await api.post("/api/v1/auth/refresh", json=current)).status_code == 401


async def test_timestamps_are_returned_with_timezone(api: AsyncClient, register_org: RegisterOrg):
    headers = await register_org("a")
    customer_id = await create_customer(api, headers)
    customer = await api.get(f"/api/v1/sales/customers/{customer_id}", headers=headers)
    assert customer.json()["data"]["created_at"].endswith(("Z", "+00:00"))


# ── Orders ────────────────────────────────────────────────────────
async def test_create_order_returns_items_and_total(api: AsyncClient, register_org: RegisterOrg):
    headers = await register_org("a")
    body = order_body(await create_customer(api, headers), await create_product(api, headers))
    created = await create(api, headers, "/sales/orders", body)
    assert float(created["total_amount"]) == 450
    assert len(created["items"]) == 1

    stored = await api.get(f"/api/v1/sales/orders/{created['id']}", headers=headers)
    assert stored.status_code == 200
    assert float(stored.json()["data"]["total_amount"]) == 450
    assert len(stored.json()["data"]["items"]) == 1


# ── Invoices ──────────────────────────────────────────────────────
async def test_invoice_numbers_are_independent_per_organization(api: AsyncClient, register_org: RegisterOrg):
    for name in ("a", "b"):
        headers = await register_org(name)
        assert (await create(api, headers, "/finance/invoices", INVOICE))["invoice_number"] == "INV-2026-0001"


async def test_invoice_numbering_survives_deletion_and_follows_issue_year(
    api: AsyncClient, register_org: RegisterOrg
):
    headers = await register_org("a")
    first = await create(api, headers, "/finance/invoices", INVOICE)
    await create(api, headers, "/finance/invoices", INVOICE)
    assert (await api.delete(f"/api/v1/finance/invoices/{first['id']}", headers=headers)).status_code == 200
    assert (await create(api, headers, "/finance/invoices", INVOICE))["invoice_number"] == "INV-2026-0003"

    next_year = INVOICE | {"issue_date": "2027-01-01", "due_date": "2027-02-01"}
    assert (await create(api, headers, "/finance/invoices", next_year))["invoice_number"] == "INV-2027-0001"


async def test_concurrent_invoices_get_distinct_numbers(api: AsyncClient, register_org: RegisterOrg):
    headers = await register_org("a")
    created = await asyncio.gather(*(create(api, headers, "/finance/invoices", INVOICE) for _ in range(8)))
    assert {i["invoice_number"] for i in created} == {f"INV-2026-{n:04d}" for n in range(1, 9)}


async def test_duplicate_manual_invoice_number_is_a_conflict(api: AsyncClient, register_org: RegisterOrg):
    headers = await register_org("a")
    body = INVOICE | {"invoice_number": "CUSTOM-1"}
    await create(api, headers, "/finance/invoices", body)
    assert (await api.post("/api/v1/finance/invoices", headers=headers, json=body)).status_code == 409


# ── Tenant isolation ──────────────────────────────────────────────
async def test_other_tenants_records_are_invisible(api: AsyncClient, register_org: RegisterOrg):
    a, b = await register_org("a"), await register_org("b")
    customer_id, product_id = await create_customer(api, a), await create_product(api, a)
    order = await create(api, a, "/sales/orders", order_body(customer_id, product_id))
    invoice = await create(api, a, "/finance/invoices", INVOICE)
    expense = await create(
        api, a, "/finance/expenses",
        {"category": "Rent", "description": "Office", "amount": "10", "expense_date": "2026-01-01"},
    )
    upload = await api.post(
        "/api/v1/documents/upload", headers=a, files={"file": ("a.png", b"\x89PNG\r\n\x1a\n", "image/png")}
    )
    assert upload.status_code == 201, upload.text

    for path in (
        f"/sales/customers/{customer_id}",
        f"/sales/orders/{order['id']}",
        f"/finance/invoices/{invoice['id']}",
        f"/finance/expenses/{expense['id']}",
        f"/documents/{upload.json()['data']['id']}",
    ):
        assert (await api.get(f"/api/v1{path}", headers=a)).status_code == 200, path
        assert (await api.get(f"/api/v1{path}", headers=b)).status_code == 404, path

    assert (await api.patch(f"/api/v1/sales/products/{product_id}", headers=b, json={"name": "x"})).status_code == 404
    assert (await api.delete(f"/api/v1/finance/invoices/{invoice['id']}", headers=b)).status_code == 404

    for path in ("/sales/customers", "/sales/products", "/sales/orders", "/finance/invoices", "/finance/expenses"):
        assert (await api.get(f"/api/v1{path}", headers=b)).json()["data"]["items"] == [], path
    assert (await api.get("/api/v1/documents/", headers=b)).json()["data"] == []


@pytest.mark.parametrize("foreign", ["customer", "product"])
async def test_order_cannot_reference_another_tenant(api: AsyncClient, register_org: RegisterOrg, foreign: str):
    a, b = await register_org("a"), await register_org("b")
    customer_id = await create_customer(api, a if foreign == "customer" else b)
    products = [await create_product(api, b)]
    if foreign == "product":
        products.append(await create_product(api, a))

    response = await api.post("/api/v1/sales/orders", headers=b, json=order_body(customer_id, *products))
    assert response.status_code == 404
    assert (await api.get("/api/v1/sales/orders", headers=b)).json()["data"]["total"] == 0


async def test_invoice_and_product_cannot_reference_another_tenant(api: AsyncClient, register_org: RegisterOrg):
    a, b = await register_org("a"), await register_org("b")
    customer_id = await create_customer(api, a)
    supplier_id = (await create(api, a, "/sales/suppliers", {"name": "Supplier A"}))["id"]

    invoice = INVOICE | {"customer_id": customer_id}
    assert (await api.post("/api/v1/finance/invoices", headers=b, json=invoice)).status_code == 404
    product = {"name": "P", "sku": "S", "price": "1", "cost": "1", "supplier_id": supplier_id}
    assert (await api.post("/api/v1/sales/products", headers=b, json=product)).status_code == 404
    assert (await api.post("/api/v1/sales/products", headers=a, json=product)).status_code == 201
