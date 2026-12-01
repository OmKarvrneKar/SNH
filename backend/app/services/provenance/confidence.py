"""Deterministic confidence calculation and corroboration updates."""

from typing import Optional, Tuple

from app.core.config import CERTAINTY_MULTIPLIERS, SOURCE_RELIABILITY_DEFAULTS
from app.core.enums import CertaintyLevel, SourceType


def resolve_source_reliability(
    source_type: SourceType,
    override: Optional[float] = None,
) -> float:
    """Return explicit reliability override or deterministic default for source_type."""
    if override is not None:
        return max(0.0, min(1.0, float(override)))
    return SOURCE_RELIABILITY_DEFAULTS.get(source_type.value, 0.80)


def compute_effective_confidence(
    extraction_confidence: float,
    source_type: SourceType,
    certainty_level: CertaintyLevel,
    source_reliability_override: Optional[float] = None,
) -> Tuple[float, float]:
    """
    Deterministically compute effective_confidence = clamp(extraction * reliability * certainty_factor).
    Returns (effective_confidence, resolved_source_reliability).
    """
    reliability = resolve_source_reliability(source_type, source_reliability_override)
    certainty_factor = CERTAINTY_MULTIPLIERS.get(certainty_level.value, 1.0)
    raw_score = float(extraction_confidence) * reliability * certainty_factor
    clamped = round(max(0.0, min(1.0, raw_score)), 4)
    return clamped, reliability


def boost_corroborated_confidence(existing_confidence: float, incoming_confidence: float) -> float:
    """
    Noisy-OR diminishing-returns corroboration boost capped at 0.99.
    Uncertain incoming statements contribute minimal weight.
    """
    boosted = 1.0 - (1.0 - float(existing_confidence)) * (1.0 - 0.5 * float(incoming_confidence))
    return round(min(0.99, max(float(existing_confidence), boosted)), 4)

