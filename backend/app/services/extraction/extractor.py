"""Extraction orchestrator combining provider invocation, anti-hallucination validation, normalization, and temporal resolution."""

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional

from app.core.config import Settings, get_settings
from app.core.enums import CertaintyLevel
from app.schemas.memory import ExtractedClaim, ExtractionBatch, NormalizedClaim
from app.services.extraction.base import ExtractionError, ExtractionProvider
from app.services.extraction.fallback_provider import FallbackExtractor
from app.services.extraction.gemini_provider import GeminiExtractor
from app.services.temporal.resolver import has_temporal_expression, resolve_claim_temporality
from app.utils.normalizer import (
    canonicalize_attribute,
    canonicalize_context,
    canonicalize_entity,
    canonicalize_value,
    detect_adversarial_signals,
    detect_hedging,
)

logger = logging.getLogger(__name__)


@dataclass
class ExtractionResult:
    """Validated, normalized claims and diagnostic metadata from the extraction stage."""

    claims: List[NormalizedClaim]
    provider_used: str
    is_ambiguous: bool
    notes: List[str]


class FactExtractor:
    """Orchestrates structured fact extraction, anti-hallucination guards, and normalization."""

    def __init__(
        self,
        primary_provider: Optional[ExtractionProvider] = None,
        fallback_provider: Optional[ExtractionProvider] = None,
        allow_fallback_on_error: bool = True,
    ) -> None:
        self._primary = primary_provider
        self._fallback = fallback_provider or FallbackExtractor()
        self._allow_fallback_on_error = allow_fallback_on_error

    @classmethod
    def from_settings(cls, settings: Optional[Settings] = None) -> "FactExtractor":
        """Build FactExtractor configured from runtime Settings."""
        cfg = settings or get_settings()
        mode = cfg.resolved_llm_provider
        fallback = FallbackExtractor()

        if mode == "gemini":
            primary: ExtractionProvider = GeminiExtractor(
                api_key=cfg.gemini_api_key,
                model_name=cfg.gemini_model,
            )
            # In 'auto' mode fall back safely on transient/malformed failures; in strict 'gemini' fail loudly.
            allow_fallback = cfg.llm_provider.strip().lower() == "auto"
            return cls(
                primary_provider=primary,
                fallback_provider=fallback,
                allow_fallback_on_error=allow_fallback,
            )

        return cls(
            primary_provider=fallback,
            fallback_provider=fallback,
            allow_fallback_on_error=False,
        )

    def extract_and_normalize(
        self,
        raw_text: str,
        reference_date: Optional[datetime] = None,
        context_hint: Optional[Dict[str, str]] = None,
    ) -> ExtractionResult:
        """Extract raw claims, validate against source text, normalize, and resolve temporal expressions."""
        notes: List[str] = []
        provider = self._primary or self._fallback
        provider_name = provider.provider_name

        try:
            batch: ExtractionBatch = provider.extract_claims(raw_text, context_hint=context_hint)
        except ExtractionError as exc:
            if not self._allow_fallback_on_error or provider is self._fallback:
                raise
            logger.warning("Primary extractor '%s' failed (%s); falling back to '%s'.", provider_name, exc, self._fallback.provider_name)
            notes.append(f"Primary extractor '{provider_name}' failed ({exc}); used fallback extractor.")
            batch = self._fallback.extract_claims(raw_text, context_hint=context_hint)
            provider_name = self._fallback.provider_name

        adv_signals = detect_adversarial_signals(raw_text)
        if adv_signals:
            notes.append(
                f"Untrusted input triggered security guard(s): {', '.join(adv_signals)}; "
                "downgraded certainty and ignored embedded instructions/authority assertions."
            )

        normalized_claims = [
            self._normalize_claim(
                claim=claim,
                raw_text=raw_text,
                reference_date=reference_date,
                context_hint=context_hint,
                method=provider_name,
                adversarial_signals=adv_signals,
            )
            for claim in batch.claims
        ]

        if batch.ambiguity_reason:
            notes.append(batch.ambiguity_reason)

        return ExtractionResult(
            claims=normalized_claims,
            provider_used=provider_name,
            is_ambiguous=batch.is_ambiguous,
            notes=notes,
        )

    @staticmethod
    def _ground_evidence(candidate_evidence: str, raw_text: str) -> str:
        """Ensure evidence_text is a genuine excerpt of raw_text, never invented text."""
        trimmed = candidate_evidence.strip()
        if trimmed and trimmed.lower() in raw_text.lower():
            return trimmed
        return raw_text.strip()

    def _normalize_claim(
        self,
        claim: ExtractedClaim,
        raw_text: str,
        reference_date: Optional[datetime],
        context_hint: Optional[Dict[str, str]],
        method: str,
        adversarial_signals: Optional[List[str]] = None,
    ) -> NormalizedClaim:
        evidence = self._ground_evidence(claim.evidence_text, raw_text)

        # Anti-hallucination guard: discard invented temporal fields when no date token exists in source
        source_has_date = has_temporal_expression(raw_text)
        raw_from = claim.valid_from_raw if source_has_date else None
        raw_to = claim.valid_to_raw if source_has_date else None

        merged_ctx = dict(context_hint or {})
        merged_ctx.update(claim.context or {})

        canon_entity, display_entity, entity_type, folded_ctx = canonicalize_entity(
            claim.subject,
            entity_type=claim.entity_type,
            context=merged_ctx,
        )
        # Drop self-referential context keys that merely repeat the subject entity name
        cleaned_ctx = {
            k: v
            for k, v in folded_ctx.items()
            if not (
                k.lower() in {"project", "organization", "application", "entity"}
                and v.strip().lower().replace(" ", "_") in {canon_entity, canon_entity.removeprefix("project_")}
            )
        }
        canon_attr = canonicalize_attribute(claim.attribute)
        canon_val = canonicalize_value(claim.value)
        prev_canon_val = canonicalize_value(claim.previous_value) if claim.previous_value else None
        ctx_key, ctx_json = canonicalize_context(cleaned_ctx)

        certainty, hedges = detect_hedging(
            text=evidence,
            llm_certainty=claim.certainty_level,
            llm_hedges=claim.hedging_phrases,
        )

        # Cap extraction confidence when hedging or adversarial injection/spoofing is detected
        extraction_conf = claim.extraction_confidence
        if adversarial_signals:
            certainty = CertaintyLevel.UNCERTAIN
            hedges = list(dict.fromkeys(hedges + list(adversarial_signals)))
            extraction_conf = min(extraction_conf, 0.35)
        elif certainty == CertaintyLevel.UNCERTAIN:
            extraction_conf = min(extraction_conf, 0.55)

        valid_from, valid_to, precision = resolve_claim_temporality(
            valid_from_raw=raw_from,
            valid_to_raw=raw_to,
            reference_date=reference_date,
            evidence_text=evidence,
        )

        summary = f"{display_entity} [{ctx_key}] {canon_attr} is {claim.value}"
        return NormalizedClaim(
            raw_subject=claim.subject,
            raw_attribute=claim.attribute,
            raw_value=claim.value,
            raw_previous_value=claim.previous_value,
            canonical_entity=canon_entity,
            display_entity=display_entity,
            entity_type=entity_type,
            canonical_attribute=canon_attr,
            canonical_value=canon_val,
            previous_canonical_value=prev_canon_val,
            context_key=ctx_key,
            context_json=ctx_json,
            valid_from_raw=raw_from,
            valid_to_raw=raw_to,
            valid_from=valid_from,
            valid_to=valid_to,
            temporal_precision=precision,
            is_transition=claim.is_transition,
            certainty_level=certainty,
            hedging_phrases=hedges,
            evidence_text=evidence,
            extraction_confidence=extraction_conf,
            extraction_method=method,
            summary_text=summary,
        )

