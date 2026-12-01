"""Unit tests for the pure 7-way conflict classifier and confidence math."""

from datetime import datetime, timezone

from app.core.enums import (
    CertaintyLevel,
    MemoryStatus,
    ResolutionCategory,
    ResolutionState,
    SourceType,
    TemporalPrecision,
    VerificationStatus,
)
from app.services.conflict_engine.classifier import (
    ClaimSnapshot,
    ConflictThresholds,
    MemorySnapshot,
    are_values_equivalent,
    classify_conflict,
)
from app.services.provenance.confidence import (
    boost_corroborated_confidence,
    compute_effective_confidence,
)


NOV_1 = datetime(2026, 11, 1, tzinfo=timezone.utc)
NOV_28 = datetime(2026, 11, 28, tzinfo=timezone.utc)
JAN_2027 = datetime(2027, 1, 15, tzinfo=timezone.utc)


def _claim(**overrides) -> ClaimSnapshot:
    defaults = dict(
        canonical_entity="project_atlas",
        attribute="backend_framework",
        raw_value="Flask",
        normalized_value="flask",
        previous_normalized_value=None,
        context_key="scope:default",
        valid_from=None,
        valid_to=None,
        temporal_precision=TemporalPrecision.UNKNOWN,
        is_transition=False,
        certainty_level=CertaintyLevel.DEFINITE,
        hedging_phrases=[],
        effective_confidence=0.85,
        source_reliability=0.85,
        evidence_text="Project Atlas uses Flask.",
    )
    defaults.update(overrides)
    return ClaimSnapshot(**defaults)


def _existing(**overrides) -> MemorySnapshot:
    defaults = dict(
        id="mem-existing-1",
        attribute="backend_framework",
        raw_value="Flask",
        normalized_value="flask",
        context_key="scope:default",
        valid_from=NOV_1,
        valid_to=None,
        status=MemoryStatus.CURRENT,
        verification_status=VerificationStatus.CONFIRMED,
        confidence=0.85,
        semantic_similarity=0.95,
    )
    defaults.update(overrides)
    return MemorySnapshot(**defaults)


def test_confidence_math_and_corroboration():
    """Deterministic confidence scaling and corroboration boost behave monotonically."""
    eff_def, rel = compute_effective_confidence(0.90, SourceType.USER_STATEMENT, CertaintyLevel.DEFINITE)
    assert rel == 0.85
    assert eff_def == 0.765

    eff_hedged, _ = compute_effective_confidence(0.55, SourceType.USER_STATEMENT, CertaintyLevel.UNCERTAIN)
    assert eff_hedged < 0.30

    boosted = boost_corroborated_confidence(0.75, 0.80)
    assert 0.75 < boosted <= 0.99


def test_value_equivalence_guards_versions_and_distinct_frameworks():
    """Equivalence detects paraphrases while rejecting distinct versions or tools."""
    assert are_values_equivalent("Postgres DB", "postgresql", "PostgreSQL", "postgresql") is True
    assert are_values_equivalent("FastAPI framework", "fastapi framework", "FastAPI", "fastapi") is True
    assert are_values_equivalent("Python 3.10", "python 3.10", "Python 3.12", "python 3.12") is False
    assert are_values_equivalent("Flask", "flask", "FastAPI", "fastapi", semantic_similarity=0.95) is False


def test_classifier_all_seven_outcomes():
    """Verify INSERT, DUPLICATE_MERGE, SUPERSEDE, COEXIST, CONTRADICT, REJECT, and REVIEW."""
    thresholds = ConflictThresholds()

    # 1. INSERT
    d_insert = classify_conflict(_claim(), same_context_active=[], other_context_active=[], thresholds=thresholds)
    assert d_insert.resolution == ResolutionCategory.INSERT
    assert d_insert.incoming_memory_status == MemoryStatus.CURRENT

    # 2. DUPLICATE_MERGE
    d_dup = classify_conflict(
        _claim(raw_value="Flask framework", normalized_value="flask framework"),
        same_context_active=[_existing()],
        other_context_active=[],
        thresholds=thresholds,
    )
    assert d_dup.resolution == ResolutionCategory.DUPLICATE_MERGE
    assert d_dup.target_memory_id == "mem-existing-1"

    # 3. SUPERSEDE
    d_sup = classify_conflict(
        _claim(
            raw_value="FastAPI",
            normalized_value="fastapi",
            previous_normalized_value="flask",
            valid_from=NOV_28,
            temporal_precision=TemporalPrecision.EXACT_DATE,
            is_transition=True,
        ),
        same_context_active=[_existing()],
        other_context_active=[],
        thresholds=thresholds,
    )
    assert d_sup.resolution == ResolutionCategory.SUPERSEDE
    assert d_sup.supersede_target_valid_to == NOV_28
    assert d_sup.target_memory_id == "mem-existing-1"

    # 4. COEXIST
    d_coex = classify_conflict(
        _claim(raw_value="Django", normalized_value="django", context_key="service:admin_service"),
        same_context_active=[],
        other_context_active=[_existing(raw_value="FastAPI", normalized_value="fastapi")],
        thresholds=thresholds,
    )
    assert d_coex.resolution == ResolutionCategory.COEXIST
    assert d_coex.incoming_memory_status == MemoryStatus.CURRENT

    # 5. CONTRADICT (simultaneous confident disagreement without transition cues)
    d_contra = classify_conflict(
        _claim(raw_value="Ruby on Rails", normalized_value="ruby on rails", is_transition=False),
        same_context_active=[_existing(raw_value="FastAPI", normalized_value="fastapi")],
        other_context_active=[],
        thresholds=thresholds,
    )
    assert d_contra.resolution == ResolutionCategory.CONTRADICT
    assert d_contra.resolution_state == ResolutionState.OPEN
    assert d_contra.incoming_memory_status == MemoryStatus.DISPUTED

    # 6. REJECT (unreliable source)
    d_reject = classify_conflict(
        _claim(raw_value="Go", normalized_value="go", source_reliability=0.25, effective_confidence=0.20),
        same_context_active=[_existing()],
        other_context_active=[],
        thresholds=thresholds,
    )
    assert d_reject.resolution == ResolutionCategory.REJECT
    assert d_reject.incoming_memory_status is None

    # 7. REVIEW (hedged / uncertain claim)
    d_review = classify_conflict(
        _claim(
            raw_value="Node.js",
            normalized_value="nodejs",
            certainty_level=CertaintyLevel.UNCERTAIN,
            hedging_phrases=["I think", "not sure"],
            effective_confidence=0.19,
            source_reliability=0.85,
        ),
        same_context_active=[_existing(raw_value="FastAPI", normalized_value="fastapi")],
        other_context_active=[],
        thresholds=thresholds,
    )
    assert d_review.resolution == ResolutionCategory.REVIEW
    assert d_review.resolution_state == ResolutionState.OPEN
    assert d_review.incoming_memory_status == MemoryStatus.PENDING_REVIEW


def test_classifier_temporal_non_overlap_and_future_protection():
    """Non-overlapping past facts insert cleanly as HISTORICAL; future transitions queue as REVIEW."""
    d_past = classify_conflict(
        _claim(
            raw_value="Bottle",
            normalized_value="bottle",
            valid_from=datetime(2024, 1, 1, tzinfo=timezone.utc),
            valid_to=datetime(2025, 1, 1, tzinfo=timezone.utc),
            temporal_precision=TemporalPrecision.APPROXIMATE,
        ),
        same_context_active=[_existing(valid_from=NOV_28, raw_value="FastAPI", normalized_value="fastapi")],
        other_context_active=[],
    )
    assert d_past.resolution == ResolutionCategory.INSERT
    assert d_past.incoming_memory_status == MemoryStatus.HISTORICAL

    d_future = classify_conflict(
        _claim(
            raw_value="Litestar",
            normalized_value="litestar",
            valid_from=JAN_2027,
            temporal_precision=TemporalPrecision.FUTURE,
            is_transition=True,
        ),
        same_context_active=[_existing(valid_from=NOV_28, raw_value="FastAPI", normalized_value="fastapi")],
        other_context_active=[],
    )
    assert d_future.resolution == ResolutionCategory.REVIEW
    assert d_future.incoming_memory_status == MemoryStatus.PENDING_REVIEW

