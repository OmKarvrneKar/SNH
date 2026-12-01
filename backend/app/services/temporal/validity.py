"""Deterministic bi-temporal interval comparisons and timezone normalization."""

from datetime import datetime, timezone
from typing import Optional


def ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize datetimes (including naive SQLite readbacks) to UTC-aware datetimes."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def intervals_overlap(
    start_a: Optional[datetime],
    end_a: Optional[datetime],
    start_b: Optional[datetime],
    end_b: Optional[datetime],
) -> bool:
    """
    Check whether two half-open validity intervals [start, end) overlap.
    None on start means (-inf) and None on end means (+inf).
    Adjacent intervals like [t0, t1) and [t1, t2) do NOT overlap.
    """
    sa = ensure_utc(start_a)
    ea = ensure_utc(end_a)
    sb = ensure_utc(start_b)
    eb = ensure_utc(end_b)

    left_before_right = sa is None or eb is None or sa < eb
    right_before_left = sb is None or ea is None or sb < ea
    return left_before_right and right_before_left


def is_valid_at(
    valid_from: Optional[datetime],
    valid_to: Optional[datetime],
    target_dt: datetime,
) -> bool:
    """Return True if a memory interval covers target_dt under [valid_from, valid_to)."""
    vf = ensure_utc(valid_from)
    vt = ensure_utc(valid_to)
    target = ensure_utc(target_dt)
    assert target is not None

    starts_ok = vf is None or vf <= target
    ends_ok = vt is None or target < vt
    return starts_ok and ends_ok

