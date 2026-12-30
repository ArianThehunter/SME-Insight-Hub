"""
Request rate limiting, keyed by client IP address.

Counters live in this process's memory: they reset on restart and are not shared
between instances.

The overall limit works on raw requests instead of looking up the matched route. Libraries
that look it up stop limiting, without any error, when FastAPI changes how routers are nested.
"""

import math
import time

from fastapi import HTTPException, Request, status
from fastapi.responses import JSONResponse
from limits import parse
from limits.storage import MemoryStorage
from limits.strategies import FixedWindowRateLimiter
from starlette.types import ASGIApp, Receive, Scope, Send

from src.config import get_settings

settings = get_settings()

DEFAULT_LIMIT = parse(settings.RATE_LIMIT_DEFAULT)
AUTH_LIMIT = parse(settings.RATE_LIMIT_AUTH)
HEALTH_PATHS = {"/health", "/healthz", "/readyz"}
LIMIT_MESSAGE = "Too many requests. Please wait a minute and try again."

storage = MemoryStorage()
_limiter = FixedWindowRateLimiter(storage)


def _seconds_until_allowed(limit, *key: str) -> int | None:
    """Count one request. Returns None if it is allowed, else how long to wait."""
    if _limiter.hit(limit, *key):
        return None
    return max(1, math.ceil(_limiter.get_window_stats(limit, *key).reset_time - time.time()))


class RateLimitMiddleware:
    """One request budget per client, shared by every path except health checks."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"] not in HEALTH_PATHS:
            request = Request(scope)
            wait = _seconds_until_allowed(DEFAULT_LIMIT, "overall", _client_ip(request))
            if wait is not None:
                response = JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={"success": False, "message": LIMIT_MESSAGE, "detail": {}, "path": str(request.url)},
                    headers={"Retry-After": str(wait)},
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


async def limit_auth_attempts(request: Request) -> None:
    """Dependency adding a stricter budget, separate for each endpoint that uses it."""
    wait = _seconds_until_allowed(AUTH_LIMIT, "auth", request.url.path, _client_ip(request))
    if wait is not None:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, LIMIT_MESSAGE, headers={"Retry-After": str(wait)})


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"
