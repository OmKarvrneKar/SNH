"""Lightweight security guards for destructive operations and LLM-triggering routes."""

import hmac
import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Optional

from fastapi import Header, HTTPException, Request

from app.core.config import get_settings

_RATE_LOCK = threading.Lock()
_REQUEST_BUCKETS: Dict[str, Deque[float]] = defaultdict(deque)


def reset_rate_limiter() -> None:
    """Clear tracked request timestamps (used by unit tests)."""
    with _RATE_LOCK:
        _REQUEST_BUCKETS.clear()


def require_destructive_guard(
    x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key"),
) -> None:
    """Guard destructive database reset/overwrite endpoints in public deployments.

    Local development keeps `allow_destructive_demo_routes=True` and `admin_api_key=""`
    so interactive demos work out of the box. Production deployments should either set
    `ALLOW_DESTRUCTIVE_DEMO_ROUTES=false` or configure `ADMIN_API_KEY`.
    """
    settings = get_settings()
    configured_key = settings.admin_api_key.strip()

    if configured_key:
        provided = (x_admin_key or "").strip()
        if not provided or not hmac.compare_digest(provided, configured_key):
            raise HTTPException(
                status_code=403,
                detail="Admin key required for destructive or benchmark-triggering operations.",
            )
        return

    if not settings.allow_destructive_demo_routes:
        raise HTTPException(
            status_code=403,
            detail="Destructive demo routes are disabled in this deployment.",
        )


def enforce_llm_rate_limit(request: Request) -> None:
    """Apply a sliding-window per-client rate limit to AI/LLM endpoints."""
    settings = get_settings()
    limit = settings.llm_rate_limit_per_minute
    if limit <= 0:
        return

    client_host = request.client.host if request.client else "unknown"
    now = time.monotonic()
    cutoff = now - 60.0

    with _RATE_LOCK:
        bucket = _REQUEST_BUCKETS[client_host]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded ({limit} AI requests/minute). Please wait and retry.",
            )
        bucket.append(now)

