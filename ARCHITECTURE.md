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

## Containers

`docker-compose.yml` runs the same images as production:

1. `postgres` starts and becomes healthy.
2. `migrate` applies the migrations once and exits.
3. `backend` starts only if that succeeded, and is ready once `/readyz` confirms the schema version.
4. `frontend` starts last.

Both application images run as non-root users with every Linux capability dropped, and code they cannot
modify. Every container has CPU and memory limits. The frontend uses SvelteKit's Node adapter in Docker
and the Vercel adapter otherwise.

CI pins actions and the scanner by hash, has read-only permissions, and blocks known vulnerabilities.
npm findings that need the SvelteKit 3 upgrade are listed, with reasons, in `frontend/scripts/audit.mjs`.

## Tenant isolation

Every business table has an `org_id`, taken from the authenticated user and never from the request.

- **Reads and updates** filter by `org_id`. Another tenant's record returns 404, so its existence is not revealed.
- **References** in a request body (an order's customer and products, an invoice's customer, a
  product's supplier) are checked for ownership before the write. A foreign key alone only proves
  that the row exists.
- **Enforcement** is in application code. PostgreSQL row-level security is planned as a second layer.

## Security controls

| Risk | Control |
|---|---|
| Forged tokens | Outside development and testing, startup fails if the JWT secret is a published default or under 32 characters |
| Password guessing and floods | Per-IP limits: 100 requests/minute overall, and 10/minute on each of login, register, refresh and sign-out |
| Stolen refresh token | Tokens rotate on use. Reusing an old one revokes every token from that login and writes an audit entry |
| Lingering sessions | Signing out revokes that login on the server and leaves the user's other devices signed in |
| Disguised files | The type is decided by the file's contents, not the browser's claim; mismatches return 415 |
| Oversized input | Bodies are cut off while being received. Unpacked XLSX size and import rows are also capped |
| Path traversal | Files are stored under random names; the user's filename is only kept as text |

Known limits:

- Rate-limit counters are in memory, so several instances would each keep their own.
- After a refresh token is revoked, access tokens already issued still work until they expire (30 minutes).
- A client that loses the response to a refresh and retries it looks like a thief and must log in again.
  The frontend allows only one refresh at a time across tabs to avoid causing this itself.
- bcrypt only uses the first 72 bytes of a password, which is 24 Bengali letters.
- Tokens are kept in `localStorage`, so a script injection could read them.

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
