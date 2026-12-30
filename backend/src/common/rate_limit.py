"""
Request rate limiting, keyed by client IP address.

Counters live in this process's memory: they reset on restart and are not shared
between instances.
"""

from fastapi import Request, status
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.util import get_remote_address

from src.config import get_settings

settings = get_settings()

# The application limit is one budget per client across all endpoints. Endpoints decorated
# with @limiter.limit(...) use their own, stricter budget instead.
limiter = Limiter(key_func=get_remote_address, application_limits=[settings.RATE_LIMIT_DEFAULT])


# Must stay synchronous: the slowapi middleware ignores async handlers
def rate_limit_exceeded_handler(request: Request, exc: Exception) -> JSONResponse:
    """Report an exceeded limit in the application's standard error format."""
    return JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content={
            "success": False,
            "message": "Too many requests. Please wait a minute and try again.",
            "detail": {},
            "path": str(request.url),
        },
        headers={"Retry-After": "60"},
    )
