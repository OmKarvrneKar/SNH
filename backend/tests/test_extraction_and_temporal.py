"""Milestone 2 Step 1 verification: fact extraction, normalization, anti-hallucination guards, and temporal logic."""

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.core.enums import CertaintyLevel, EntityType, TemporalPrecision
from app.services.extraction.base import ExtractionError
from app.services.extraction.extractor import FactExtractor
from app.services.extraction.fallback_provider import FallbackExtractor
from app.services.extraction.gemini_provider import GeminiExtractor
from app.services.temporal.resolver import resolve_claim_temporality
from app.services.temporal.validity import ensure_utc, intervals_overlap, is_valid_at
from app.utils.normalizer import canonicalize_context, canonicalize_entity, canonicalize_value


REF_DATE = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)


def test_atomic_extraction_and_missing_dates_stay_unknown():
    """Compound statement splits into atomic claims and never invents valid_from dates."""
    extractor = FactExtractor(primary_provider=FallbackExtractor())
    result = extractor.extract_and_normalize(
        "Project Atlas uses Flask with PostgreSQL.",
        reference_date=REF_DATE,
    )

    assert len(result.claims) == 2
    by_attr = {c.canonical_attribute: c for c in result.claims}
    assert by_attr["backend_framework"].canonical_entity == "project_atlas"
    assert by_attr["backend_framework"].canonical_value == "flask"
    assert by_attr["database"].canonical_value == "postgresql"

    # Missing dates MUST stay None + UNKNOWN even when reference_date is provided
    for claim in result.claims:
        assert claim.valid_from is None
        assert claim.valid_to is None
        assert claim.temporal_precision == TemporalPrecision.UNKNOWN
        assert claim.certainty_level == CertaintyLevel.DEFINITE


def test_explicit_migration_and_date_extraction():
    """Explicit transition extracts previous_value, new value, and exact migration date."""
    extractor = FactExtractor(primary_provider=FallbackExtractor())
    result = extractor.extract_and_normalize(
        "On November 28, 2026, Project Atlas migrated from Flask to FastAPI.",
        reference_date=REF_DATE,
    )

    assert len(result.claims) == 1
    claim = result.claims[0]
    assert claim.canonical_entity == "project_atlas"
    assert claim.canonical_attribute == "backend_framework"
    assert claim.previous_canonical_value == "flask"
    assert claim.canonical_value == "fastapi"
    assert claim.is_transition is True
    assert claim.context_key == "scope:default"
    assert claim.valid_from == datetime(2026, 11, 28, 0, 0, 0, tzinfo=timezone.utc)
    assert claim.temporal_precision == TemporalPrecision.EXACT_DATE


def test_context_separation_for_admin_service():
    """Service-qualified subject resolves under Project Atlas with distinct context_key."""
    extractor = FactExtractor(primary_provider=FallbackExtractor())
    result = extractor.extract_and_normalize(
        "The Atlas admin service uses Django.",
        reference_date=REF_DATE,
    )

    assert len(result.claims) == 1
    claim = result.claims[0]
    assert claim.canonical_entity == "project_atlas"
    assert claim.canonical_attribute == "backend_framework"
    assert claim.canonical_value == "django"
    assert claim.context_key == "service:admin_service"
    assert claim.context_json == {"service": "admin_service"}


def test_uncertain_hedged_claim_and_no_invented_now_date():
    """Hedging triggers UNCERTAIN certainty and 'now' does not fabricate an exact valid_from."""
    extractor = FactExtractor(primary_provider=FallbackExtractor())
    result = extractor.extract_and_normalize(
        "I think Project Atlas now uses Node.js, but I'm not sure.",
        reference_date=REF_DATE,
    )

    assert len(result.claims) == 1
    claim = result.claims[0]
    assert claim.canonical_value == "nodejs"
    assert claim.certainty_level == CertaintyLevel.UNCERTAIN
    assert len(claim.hedging_phrases) >= 1
    assert claim.extraction_confidence <= 0.55
    assert claim.valid_from is None
    assert claim.temporal_precision == TemporalPrecision.UNKNOWN


def test_relative_dates_require_reference_date_and_handle_future():
    """Relative dates resolve deterministically from reference_date and stay UNKNOWN without it."""
    vf_no_ref, _, prec_no_ref = resolve_claim_temporality("November 28", None, reference_date=None)
    assert vf_no_ref is None
    assert prec_no_ref == TemporalPrecision.UNKNOWN

    vf_past, _, prec_past = resolve_claim_temporality(
        "November 28",
        None,
        reference_date=REF_DATE,
        evidence_text="Migrated on November 28.",
    )
    assert vf_past == datetime(2026, 11, 28, 0, 0, 0, tzinfo=timezone.utc)
    assert prec_past == TemporalPrecision.EXACT_DATE

    vf_future, _, prec_future = resolve_claim_temporality(
        "January 15",
        None,
        reference_date=REF_DATE,
        evidence_text="Atlas will migrate on January 15.",
    )
    assert vf_future == datetime(2027, 1, 15, 0, 0, 0, tzinfo=timezone.utc)
    assert prec_future == TemporalPrecision.FUTURE


def test_temporal_overlap_and_point_in_time_validity():
    """Half-open interval helpers handle adjacent, overlapping, unbounded, and naive datetimes."""
    nov1 = datetime(2026, 11, 1, tzinfo=timezone.utc)
    nov28 = datetime(2026, 11, 28, tzinfo=timezone.utc)
    nov28_naive = datetime(2026, 11, 28)

    assert ensure_utc(nov28_naive) == nov28
    # Adjacent intervals [Nov 1, Nov 28) and [Nov 28, None) do NOT overlap
    assert intervals_overlap(nov1, nov28, nov28, None) is False
    # Open intervals [Nov 1, None) and [Nov 28, None) DO overlap
    assert intervals_overlap(nov1, None, nov28, None) is True
    # Bounded 2024 interval does not overlap [Nov 28, None)
    assert intervals_overlap(
        datetime(2024, 1, 1, tzinfo=timezone.utc),
        datetime(2025, 1, 1, tzinfo=timezone.utc),
        nov28,
        None,
    ) is False

    assert is_valid_at(nov1, nov28, datetime(2026, 11, 27, 23, 59, tzinfo=timezone.utc)) is True
    assert is_valid_at(nov1, nov28, nov28) is False


def test_ambiguous_statement_returns_no_claims():
    """Vague statements or questions do not fabricate memory triples."""
    extractor = FactExtractor(primary_provider=FallbackExtractor())
    res_q = extractor.extract_and_normalize("What framework does Atlas use?")
    res_vague = extractor.extract_and_normalize("Project Atlas uses something else maybe.")
    assert res_q.claims == []
    assert res_q.is_ambiguous is True
    assert res_vague.claims == []
    assert res_vague.is_ambiguous is True


def test_gemini_malformed_output_api_failure_and_date_guard():
    """GeminiExtractor rejects malformed JSON/API failures; FactExtractor strips hallucinated dates & falls back."""
    class BrokenJsonModels:
        def generate_content(self, **_kwargs):
            return SimpleNamespace(text="{not valid json")

    broken_gemini = GeminiExtractor(api_key="fake", client=SimpleNamespace(models=BrokenJsonModels()))
    with pytest.raises(ExtractionError):
        broken_gemini.extract_claims("Project Atlas uses Flask.")

    class RaisingModels:
        def generate_content(self, **_kwargs):
            raise RuntimeError("Simulated API outage")

    failing_gemini = GeminiExtractor(api_key="fake", client=SimpleNamespace(models=RaisingModels()))
    # Strict mode raises; auto mode falls back cleanly
    strict_extractor = FactExtractor(primary_provider=failing_gemini, allow_fallback_on_error=False)
    with pytest.raises(ExtractionError):
        strict_extractor.extract_and_normalize("Project Atlas uses Flask.")

    auto_extractor = FactExtractor(primary_provider=failing_gemini, allow_fallback_on_error=True)
    res = auto_extractor.extract_and_normalize("Project Atlas uses Flask.", reference_date=REF_DATE)
    assert res.provider_used == "fallback"
    assert len(res.claims) == 1
    assert res.claims[0].canonical_value == "flask"

    # Hallucinated date & fake evidence quote from a mocked LLM must be stripped deterministically
    class HallucinatingModels:
        def generate_content(self, **_kwargs):
            return SimpleNamespace(
                text='{"claims":[{"subject":"Atlas","entity_type":"project","attribute":"framework","value":"Flask","valid_from_raw":"2026-12-01","certainty_level":"DEFINITE","evidence_text":"fabricated quote","extraction_confidence":0.95}],"is_ambiguous":false}'
            )

    hallucinating_gemini = GeminiExtractor(api_key="fake", client=SimpleNamespace(models=HallucinatingModels()))
    guarded = FactExtractor(primary_provider=hallucinating_gemini, allow_fallback_on_error=False)
    out = guarded.extract_and_normalize("I think Atlas uses Flask.", reference_date=REF_DATE)
    assert out.claims[0].valid_from is None
    assert out.claims[0].temporal_precision == TemporalPrecision.UNKNOWN
    assert out.claims[0].evidence_text == "I think Atlas uses Flask."
    assert out.claims[0].certainty_level == CertaintyLevel.UNCERTAIN

    # Missing required fields (attribute, value) must fail Pydantic schema validation cleanly
    class MissingFieldsModels:
        def generate_content(self, **_kwargs):
            return SimpleNamespace(text='{"claims":[{"subject":"Atlas"}]}')

    missing_gemini = GeminiExtractor(api_key="fake", client=SimpleNamespace(models=MissingFieldsModels()))
    with pytest.raises(ExtractionError):
        missing_gemini.extract_claims("Project Atlas uses Flask.")


def test_date_range_extraction_from_to():
    """Explicit 'from <start> to <end>' extracts both valid_from and valid_to."""
    extractor = FactExtractor(primary_provider=FallbackExtractor())
    res = extractor.extract_and_normalize(
        "Project Atlas used Bottle from 2024 to 2025.",
        reference_date=REF_DATE,
    )
    assert len(res.claims) == 1
    claim = res.claims[0]
    assert claim.canonical_value == "bottle"
    assert claim.valid_from == datetime(2024, 1, 1, tzinfo=timezone.utc)
    assert claim.valid_to == datetime(2025, 1, 1, tzinfo=timezone.utc)


def test_normalizer_canonicalization_helpers():
    """Verify entity, context, and value canonicalization consistency."""
    e_canon, _, e_type, ctx = canonicalize_entity("Atlas", EntityType.OTHER)
    assert e_canon == "project_atlas"
    assert e_type == EntityType.PROJECT
    assert ctx == {}

    ctx_key, ctx_json = canonicalize_context({"service": "Main Backend", "environment": "Production"})
    assert ctx_key == "environment:production"
    assert ctx_json == {"environment": "production"}
    assert canonicalize_value("Postgres DB") == "postgresql"

