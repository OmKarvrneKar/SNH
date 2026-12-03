"""Lightweight security guards for destructive operations, public write isolation, source-trust caps, and LLM rate limits."""

import hmac
import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Optional, Tuple

from fastapi import Header, HTTPException, Request

from app.core.config import get_settings
from app.core.enums import SourceType
from app.schemas.memory import IngestRequest

_RATE_LOCK = threading.Lock()
_REQUEST_BUCKETS: Dict[str, Deque[float]] = defaultdict(deque)

ELEVATED_SOURCE_TYPES = {
    SourceType.OFFICIAL_DOC,
    SourceType.ARCHITECTURE_DECISION,
    SourceType.COMMIT,
    SourceType.TICKET,
}


def reset_rate_limiter() -> None:
    """Clear tracked request timestamps (used by unit tests)."""
    with _RATE_LOCK:
        _REQUEST_BUCKETS.clear()


def is_admin_authorized(x_admin_key: Optional[str]) -> bool:
    """Check X-Admin-Key against configured ADMIN_API_KEY using constant-time comparison."""
    configured = get_settings().admin_api_key.strip()
    if not configured:
        return False
    provided = (x_admin_key or "").strip()
    return bool(provided) and hmac.compare_digest(provided, configured)


def require_destructive_guard(
    x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key"),
) -> None:
    """Guard destructive database reset/overwrite and benchmark-triggering endpoints."""
    settings = get_settings()
    configured_key = settings.admin_api_key.strip()

    if configured_key:
        if not is_admin_authorized(x_admin_key):
            raise HTTPException(
                status_code=403,
                detail="Admin key required for destructive or benchmark-triggering operations.",
            )
        return

    if not settings.allow_destructive_demo_routes or settings.public_demo_mode:
        raise HTTPException(
            status_code=403,
            detail="Destructive demo routes are disabled in this deployment.",
        )


def require_mutation_guard(
    x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key"),
) -> None:
    """Prevent unauthorized public visitors from mutating or resolving shared workspace records."""
    settings = get_settings()
    if settings.admin_api_key.strip():
        if not is_admin_authorized(x_admin_key):
            raise HTTPException(
                status_code=403,
                detail="Admin authorization required to modify shared demonstration records.",
            )
        return

    if settings.public_demo_mode:
        raise HTTPException(
            status_code=403,
            detail="Shared database mutations are disabled in public demo mode. Use Memory Arena for isolated experiments.",
        )


def sanitize_public_ingest_payload(
    payload: IngestRequest,
    x_admin_key: Optional[str] = None,
) -> Tuple[IngestRequest, Optional[str]]:
    """Enforce public write isolation and prevent unauthenticated trusted-source spoofing."""
    settings = get_settings()
    authorized = is_admin_authorized(x_admin_key)

    if settings.public_demo_mode and not authorized:
        raise HTTPException(
            status_code=403,
            detail="Shared memory ingestion is locked in public demo mode. Use Memory Arena for isolated comparisons.",
        )

    should_cap_trust = (
        not authorized
        and (not settings.trust_unauthenticated_source_types or bool(settings.admin_api_key.strip()))
    )
    if should_cap_trust and (
        payload.source_type in ELEVATED_SOURCE_TYPES or payload.source_reliability is not None
    ):
        original_type = payload.source_type.value
        capped = payload.model_copy(
            update={
                "source_type": SourceType.USER_STATEMENT,
                "source_reliability": 0.65,
            }
        )
        note = (
            f"Unauthenticated public submission cannot claim trusted source_type '{original_type}'; "
            "downgraded server-side to 'user_statement' (reliability capped at 0.65)."
        )
        return capped, note

    return payload, None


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
