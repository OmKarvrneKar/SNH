"""Deterministic explicit and relative date resolver that never invents missing dates."""

import calendar
import re
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

from app.core.enums import TemporalPrecision
from app.services.temporal.validity import ensure_utc

MONTH_MAP = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

DATE_TOKEN_PATTERN = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}|"
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
    r"\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?|"
    r"\d{1,2}(?:st|nd|rd|th)?\s+"
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
    r"(?:,?\s+\d{4})?|"
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{4}|"
    r"(?:in|during|before|after|since|from)\s+\d{4}|"
    r"today|yesterday|tomorrow|\d+\s+days?\s+ago|last\s+week|next\s+week)\b",
    re.IGNORECASE,
)


def has_temporal_expression(text: str) -> bool:
    """Return True if raw input contains a recognizable date or relative temporal phrase."""
    return bool(DATE_TOKEN_PATTERN.search(text))


def _day_start_utc(year: int, month: int, day: int) -> Optional[datetime]:
    max_day = calendar.monthrange(year, month)[1]
    if day < 1 or day > max_day:
        return None
    return datetime(year, month, day, 0, 0, 0, tzinfo=timezone.utc)


def _parse_single_date(
    raw: Optional[str],
    reference_date: Optional[datetime],
    prefer_future: bool = False,
) -> Tuple[Optional[datetime], Optional[datetime], TemporalPrecision]:
    """
    Parse an explicit or relative date string.
    Returns (point_or_range_start, optional_implied_range_end, temporal_precision).
    Never falls back to machine current date when reference_date is None.
    """
    if not raw:
        return None, None, TemporalPrecision.UNKNOWN

    cleaned = raw.strip()
    cleaned = re.sub(r"^(?:on|since|from|before|after|in|during|until|by)\s+", "", cleaned, flags=re.IGNORECASE).strip()
    lower = cleaned.lower()
    if not lower or lower in {"unknown", "now", "currently", "present"}:
        return None, None, TemporalPrecision.UNKNOWN

    ref = ensure_utc(reference_date)

    # 1. ISO YYYY-MM-DD or full ISO datetime
    iso_match = re.match(r"^(\d{4})-(\d{2})-(\d{2})(?:[T\s].*)?$", cleaned)
    if iso_match:
        try:
            dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
            dt = ensure_utc(dt)
            precision = TemporalPrecision.FUTURE if (ref and dt and dt > ref) else TemporalPrecision.EXACT_DATE
            return dt, None, precision
        except ValueError:
            return None, None, TemporalPrecision.UNKNOWN

    # 2. Month Day, Year (e.g. "November 28, 2026" or "Nov 28 2026")
    mdy_match = re.match(
        r"^([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?$",
        lower,
    )
    if mdy_match and mdy_match.group(1) in MONTH_MAP:
        month = MONTH_MAP[mdy_match.group(1)]
        day = int(mdy_match.group(2))
        year_str = mdy_match.group(3)
        if year_str:
            dt = _day_start_utc(int(year_str), month, day)
            if not dt:
                return None, None, TemporalPrecision.UNKNOWN
            precision = TemporalPrecision.FUTURE if (ref and dt > ref) else TemporalPrecision.EXACT_DATE
            return dt, None, precision

        # Relative Month + Day without year: requires reference_date
        if ref is None:
            return None, None, TemporalPrecision.UNKNOWN
        candidate = _day_start_utc(ref.year, month, day)
        if candidate is None:
            return None, None, TemporalPrecision.UNKNOWN
        if prefer_future:
            if candidate <= ref:
                candidate = _day_start_utc(ref.year + 1, month, day) or candidate
            return candidate, None, TemporalPrecision.FUTURE
        if candidate > ref:
            candidate = _day_start_utc(ref.year - 1, month, day) or candidate
        return candidate, None, TemporalPrecision.EXACT_DATE

    # 3. Day Month [Year] (e.g. "28 November 2026")
    dmy_match = re.match(
        r"^(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)(?:,?\s+(\d{4}))?$",
        lower,
    )
    if dmy_match and dmy_match.group(2) in MONTH_MAP:
        day = int(dmy_match.group(1))
        month = MONTH_MAP[dmy_match.group(2)]
        year_str = dmy_match.group(3)
        if year_str:
            dt = _day_start_utc(int(year_str), month, day)
            if not dt:
                return None, None, TemporalPrecision.UNKNOWN
            precision = TemporalPrecision.FUTURE if (ref and dt > ref) else TemporalPrecision.EXACT_DATE
            return dt, None, precision
        if ref is None:
            return None, None, TemporalPrecision.UNKNOWN
        candidate = _day_start_utc(ref.year, month, day)
        if candidate is None:
            return None, None, TemporalPrecision.UNKNOWN
        if prefer_future:
            if candidate <= ref:
                candidate = _day_start_utc(ref.year + 1, month, day) or candidate
            return candidate, None, TemporalPrecision.FUTURE
        if candidate > ref:
            candidate = _day_start_utc(ref.year - 1, month, day) or candidate
        return candidate, None, TemporalPrecision.EXACT_DATE

    # 4. Month Year (e.g. "November 2026")
    my_match = re.match(r"^([a-z]+)\s+(\d{4})$", lower)
    if my_match and my_match.group(1) in MONTH_MAP:
        month = MONTH_MAP[my_match.group(1)]
        year = int(my_match.group(2))
        start_dt = _day_start_utc(year, month, 1)
        if start_dt is None:
            return None, None, TemporalPrecision.UNKNOWN
        precision = TemporalPrecision.FUTURE if (ref and start_dt > ref) else TemporalPrecision.APPROXIMATE
        return start_dt, None, precision

    # 5. Standalone Year (e.g. "2024")
    year_match = re.match(r"^(\d{4})$", lower)
    if year_match:
        year = int(year_match.group(1))
        start_dt = _day_start_utc(year, 1, 1)
        end_dt = _day_start_utc(year + 1, 1, 1)
        precision = TemporalPrecision.FUTURE if (ref and start_dt and start_dt > ref) else TemporalPrecision.APPROXIMATE
        return start_dt, end_dt, precision

    # 6. Relative keywords (require reference_date)
    if ref is None:
        return None, None, TemporalPrecision.UNKNOWN

    ref_day = datetime(ref.year, ref.month, ref.day, 0, 0, 0, tzinfo=timezone.utc)
    if lower == "today":
        return ref_day, None, TemporalPrecision.EXACT_DATE
    if lower == "yesterday":
        return ref_day - timedelta(days=1), None, TemporalPrecision.EXACT_DATE
    if lower == "tomorrow":
        return ref_day + timedelta(days=1), None, TemporalPrecision.FUTURE
    if lower == "last week":
        return ref_day - timedelta(days=7), None, TemporalPrecision.APPROXIMATE
    if lower == "next week":
        return ref_day + timedelta(days=7), None, TemporalPrecision.FUTURE

    days_ago = re.match(r"^(\d+)\s+days?\s+ago$", lower)
    if days_ago:
        return ref_day - timedelta(days=int(days_ago.group(1))), None, TemporalPrecision.EXACT_DATE

    in_days = re.match(r"^in\s+(\d+)\s+days?$", lower)
    if in_days:
        return ref_day + timedelta(days=int(in_days.group(1))), None, TemporalPrecision.FUTURE

    return None, None, TemporalPrecision.UNKNOWN


def resolve_claim_temporality(
    valid_from_raw: Optional[str],
    valid_to_raw: Optional[str],
    reference_date: Optional[datetime],
    evidence_text: str = "",
) -> Tuple[Optional[datetime], Optional[datetime], TemporalPrecision]:
    """
    Resolve raw valid_from / valid_to strings into UTC datetimes and TemporalPrecision.
    Never invents dates when none are present or when relative dates lack a reference_date.
    """
    prefer_future = bool(re.search(r"\b(?:will|scheduled|planned|starting next)\b", evidence_text, re.IGNORECASE))

    valid_from, implied_end, from_precision = _parse_single_date(
        valid_from_raw,
        reference_date=reference_date,
        prefer_future=prefer_future,
    )

    valid_to: Optional[datetime] = None
    to_precision = TemporalPrecision.UNKNOWN
    if valid_to_raw:
        valid_to, _, to_precision = _parse_single_date(
            valid_to_raw,
            reference_date=reference_date,
            prefer_future=False,
        )
    elif implied_end is not None and re.search(r"\b(?:used|ran|was|were)\b", evidence_text, re.IGNORECASE):
        # e.g. "In 2024, Atlas used Bottle." describes a past bounded year interval [2024-01-01, 2025-01-01)
        valid_to = implied_end

    if valid_from is None and valid_to is None:
        return None, None, TemporalPrecision.UNKNOWN

    if from_precision == TemporalPrecision.FUTURE:
        return valid_from, valid_to, TemporalPrecision.FUTURE

    if valid_from is not None:
        return valid_from, valid_to, from_precision

    return None, valid_to, to_precision

