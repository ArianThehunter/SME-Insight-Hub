"""
SME Insight Hub — FastAPI Application Entry Point.
"""

import logging
from contextlib import asynccontextmanager
from typing import Any, cast

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from src.common.exceptions import (
    AppException,
    app_exception_handler,
    generic_exception_handler,
    http_exception_handler,
)
from src.common.rate_limit import limiter, rate_limit_exceeded_handler
from src.config import PUBLIC_JWT_SECRETS, get_settings
from src.middleware.body_limit import BodySizeLimitMiddleware
from src.middleware.logging import RequestLoggingMiddleware

settings = get_settings()

# ── Logging & Observability ───────────────────────────────────────
logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("sme_insight_hub")

# Initialize Sentry Error Tracking if DSN provided
if settings.SENTRY_DSN:
    import sentry_sdk
    from sentry_sdk.integrations.fastapi import FastApiIntegration
    from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration

    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        environment=settings.ENVIRONMENT,
        traces_sample_rate=settings.SENTRY_TRACES_SAMPLE_RATE,
        integrations=[
            FastApiIntegration(transaction_style="endpoint"),
            SqlalchemyIntegration(),
        ],
    )
    logger.info("🛡️ Sentry error tracking and telemetry initialized")


# ── Lifespan ──────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown events."""
    logger.info(f"🚀 Starting {settings.APP_NAME} v{settings.APP_VERSION}")
    logger.info(f"📦 Environment: {settings.ENVIRONMENT}")
    if settings.JWT_SECRET_KEY in PUBLIC_JWT_SECRETS:
        logger.warning("JWT_SECRET_KEY is a public default: anyone can forge logins. Use it for local work only.")
    yield
    logger.info(f"🛑 Shutting down {settings.APP_NAME}")


# ── Application Factory ──────────────────────────────────────────
def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""

    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description=(
            "AI-Powered Business Management & Intelligence Platform for SMEs. "
            "Combines business operations, analytics, document processing, "
            "reporting, and business intelligence into a unified platform."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
        openapi_tags=[
            {"name": "Health", "description": "Health check endpoints"},
            {"name": "Authentication", "description": "User registration, login, and token management"},
            {"name": "Dashboard", "description": "Executive dashboard and KPI data"},
            {"name": "Analytics", "description": "Business analytics and data exploration"},
            {"name": "Sales", "description": "Sales orders, revenue, and customer management"},
            {"name": "Inventory", "description": "Products, warehouses, stock management"},
            {"name": "Finance", "description": "Expenses, invoices, cash flow"},
            {"name": "Documents", "description": "PDF upload, OCR processing, data extraction"},
            {"name": "Reports", "description": "Report generation and scheduling"},
            {"name": "CRM", "description": "Customer relationship management"},
            {"name": "BI", "description": "Business Intelligence and custom dashboards"},
            {"name": "AI", "description": "AI business assistant"},
            {"name": "Admin", "description": "User, role, and permission management"},
            {"name": "Settings", "description": "Organization and system settings"},
        ],
    )

    # ── Middleware (the last one added runs first) ────────────
    # Allow 1MB on top of the file limit for multipart framing
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=(settings.MAX_UPLOAD_SIZE_MB + 1) * 1024 * 1024)

    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)
    app.add_middleware(SlowAPIMiddleware)

    app.add_middleware(RequestLoggingMiddleware)

    # Outermost, so that browsers can also read rate-limit responses
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=settings.CORS_ALLOW_CREDENTIALS,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "X-Response-Time"],
    )

    # ── Exception Handlers ────────────────────────────────────
    app.add_exception_handler(AppException, cast(Any, app_exception_handler))
    app.add_exception_handler(HTTPException, cast(Any, http_exception_handler))
    app.add_exception_handler(Exception, cast(Any, generic_exception_handler))

    # ── Routers ───────────────────────────────────────────────
    from src.analytics.router import router as analytics_router
    from src.auth.router import router as auth_router
    from src.documents.router import router as documents_router
    from src.finance.router import router as finance_router
    from src.sales.router import router as sales_router

    app.include_router(auth_router, prefix=settings.API_PREFIX)
    app.include_router(analytics_router, prefix=settings.API_PREFIX)
    app.include_router(sales_router, prefix=settings.API_PREFIX)
    app.include_router(finance_router, prefix=settings.API_PREFIX)
    app.include_router(documents_router, prefix=settings.API_PREFIX)



    # ── Health Check ──────────────────────────────────────────
    @app.get("/health", tags=["Health"])
    @limiter.exempt
    async def health_check():
        """Application health check endpoint."""
        return {
            "status": "healthy",
            "app": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "environment": settings.ENVIRONMENT,
        }

    @app.get("/", tags=["Health"])
    async def root():
        """API root — redirects to documentation."""
        return {
            "app": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "docs": "/docs",
            "health": "/health",
        }

    return app


# Create the app instance
app = create_app()
