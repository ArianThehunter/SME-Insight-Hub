# Architecture

This describes what the code does today. Planned work is listed separately at the end.

## Backend

An async FastAPI application (`backend/src`) uses SQLAlchemy with `asyncpg` on PostgreSQL 16.
Each request gets one database session, which commits on success and rolls back on any error
(`src/database.py`).

| Module | Responsibility |
|---|---|
| `auth` | Registration, login, refresh-token rotation, roles and permissions |
| `sales` | Customers, products, orders, suppliers, warehouses |
| `finance` | Expenses, invoices, financial overview |
| `documents` | Uploads, embedded PDF text extraction, CSV/XLSX import |
| `analytics` | Demo data only; not connected to the database |

## Tenant isolation

Every business table has an `org_id`, taken from the authenticated user and never from the request.

- **Reads and updates** filter by `org_id`. Another tenant's record returns 404, so its existence is not revealed.
- **References** in a request body (an order's customer and products, an invoice's customer, a
  product's supplier) are checked for ownership before the write. A foreign key alone only proves
  that the row exists.
- **Enforcement** is in application code. PostgreSQL row-level security is planned as a second layer.

## Data rules

- **Timestamps** are stored as `timestamptz`, in UTC.
- **Invoice numbers** are unique per organization. Automatic numbers are `INV-<issue year>-<n>`,
  one above the highest existing number, assigned under a per-organization advisory lock so
  concurrent requests cannot collide. Deleting the latest invoice frees its number.

## Schema changes

Alembic migrations in `backend/alembic/versions` are the only way the schema is created or changed.
The test suite builds its database from them, reverses and reapplies them, and fails if they no
longer match the models.

## Not implemented yet

Tesseract OCR execution, embeddings and hybrid retrieval, LLM answers, query logging, and the
evaluation suite. The assistant page in the frontend shows scripted replies.
