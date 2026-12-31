# SME Insight Hub

> **A full-stack business intelligence platform for Small and Medium Enterprises — built with SvelteKit, FastAPI, and PostgreSQL.**

[![Live Demo](https://img.shields.io/badge/Live%20Demo-sme--insight--hub.vercel.app-blue?style=flat-square)](https://sme-insight-hub.vercel.app)
[![License: MIT](https://img.shields.io/badge/License-MIT-green?style=flat-square)](LICENSE)
[![Svelte](https://img.shields.io/badge/Frontend-SvelteKit-orange?style=flat-square)](https://kit.svelte.dev)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?style=flat-square)](https://fastapi.tiangolo.com)
[![PostgreSQL](https://img.shields.io/badge/Database-PostgreSQL%2016-336791?style=flat-square)](https://www.postgresql.org)
[![Docker](https://img.shields.io/badge/Deploy-Docker-2496ED?style=flat-square)](https://www.docker.com)

---

## What is SME Insight Hub?

SME Insight Hub is a web application designed to help small and medium-sized businesses gain actionable insights from their data. It provides a centralized dashboard where SME owners and managers can upload documents, extract key information (including via OCR in English and Bengali), and monitor business metrics — all through a clean, responsive interface.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | SvelteKit + TypeScript + CSS |
| Backend | Python / FastAPI (async) |
| Database | PostgreSQL 16 |
| Auth | JWT (access + refresh tokens) |
| OCR | Tesseract (`eng+ben`) |
| Containerization | Docker + Docker Compose |
| CI/CD | GitHub Actions |
| Hosting | Vercel (frontend) |

---

## Project Structure

```
SME-Insight-Hub/
├── frontend/          # SvelteKit application
│   ├── src/           # Components, pages, stores
│   └── static/        # Public assets
├── backend/           # FastAPI application
│   ├── src/           # API routes, models, services
│   ├── alembic/       # Database migrations
│   ├── tests/         # Unit and PostgreSQL integration tests
│   └── uploads/       # File upload storage
├── .github/workflows/ # CI/CD pipelines
├── scripts/           # Smoke test for a running stack
├── docker-compose.yml # Multi-service Docker setup
├── .env.example       # Environment variable template
└── LICENSE
```

---

## Running It

Everything, in containers (needs Docker Compose 2.24 or newer):

```bash
docker compose up --build
```

This starts PostgreSQL, applies the database migrations, then starts the API at
http://localhost:8000/docs and the site at http://localhost:5173.

For development, with live reload:

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build backend
```

```bash
cd frontend && npm ci --ignore-scripts && PUBLIC_API_URL=http://localhost:8000/api/v1 npm run dev
```

The backend's Python packages are locked with [uv](https://docs.astral.sh/uv/). To use it without
Docker, run commands from `backend/` with `uv run`. For example, `uv run python seed.py` migrates the
database in `DATABASE_URL` and loads demo data.

### Database migrations

The API never creates or changes tables itself, and reports itself as not ready until every migration
is applied. After changing a model, generate a migration and review it before committing:

```bash
cd backend && uv run alembic revision --autogenerate -m "describe the change"
```

### Deploying

Run `alembic upgrade head` from the backend image before starting the new version. Set
`ENVIRONMENT=production` and a private `JWT_SECRET_KEY` (`openssl rand -hex 32`); the API refuses to
start in production without one. Behind a reverse proxy, also set `FORWARDED_ALLOW_IPS` so rate
limits see real client addresses. Set `PUBLIC_API_URL` on the frontend to the API's public address,
and add the site's address to `CORS_ORIGINS` on the API. [.env.example](.env.example) describes every
setting.

| Endpoint | Use it for |
|---|---|
| `/healthz` | Restarting a container that stopped responding |
| `/readyz` | Sending traffic only when the database is reachable and migrated |

### Tests

The backend's integration tests make real HTTP requests against a real PostgreSQL 16, and fail rather
than skip without one. They **erase** the database in `DATABASE_URL`, so they refuse any database whose
name does not contain `test`.

```bash
cd backend && DATABASE_URL=postgresql+asyncpg://user:password@localhost:5432/test_db uv run pytest
```

```bash
cd frontend && npm test
```

```bash
docker compose up --build --wait backend frontend && ./scripts/smoke-test.sh
```

CI runs all of these on every pull request, and also fails on known vulnerabilities in the
dependencies or on fixable high-severity ones in the images. See [ARCHITECTURE.md](ARCHITECTURE.md)
for the design.

---

## Key Features

- **Document Upload & OCR** — Upload business documents and extract text automatically, with support for both English and Bengali (`eng+ben` Tesseract).
- **JWT Authentication** — Secure login with short-lived access tokens and rotating refresh tokens.
- **Async API** — FastAPI with `asyncpg` for non-blocking database queries.
- **Containerized** — Full Docker Compose setup for reproducible local development and deployment.
- **Rate Limiting** — 100 requests per minute per client, and 10 per minute on each of login, registration and token refresh.
- **CI/CD** — GitHub Actions runs tests, dependency audits, image scans and a smoke test of the full stack.


## License

This project is licensed under the **MIT License** — see the [LICENSE](LICENSE) file for details.

© 2026 Md Readus Shalehin
