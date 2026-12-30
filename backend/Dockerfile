# ── Build stage: install locked dependencies ─────────────────
FROM python:3.12-slim AS builder

RUN pip install --no-cache-dir uv==0.11.32

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never

# Fails if uv.lock does not match pyproject.toml
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-cache

# ── Runtime stage ────────────────────────────────────────────
FROM python:3.12-slim

# Security updates newer than the base image, then the OCR tools
RUN apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-eng \
    tesseract-ocr-ben \
    poppler-utils \
    && rm -rf /var/lib/apt/lists/* \
    && addgroup --system app && adduser --system --ingroup app app

WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

# Code and packages stay owned by root, so a compromised process cannot rewrite them
COPY --from=builder /app/.venv ./.venv
COPY . .
RUN mkdir -p uploads && chown app:app uploads

USER app

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"]

# Apply migrations first, as a separate step: alembic upgrade head
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
