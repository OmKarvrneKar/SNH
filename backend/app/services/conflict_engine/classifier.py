"""Pure, stateless 7-way conflict classifier decoupled from database transactions."""

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional

from rapidfuzz import fuzz

from app.core.enums import (
    CertaintyLevel,
    MemoryStatus,
    ResolutionCategory,
    ResolutionState,
    TemporalPrecision,
    VerificationStatus,
)
from app.services.temporal.validity import ensure_utc, intervals_overlap


GENERIC_MODIFIER_WORDS = {
    "framework",
    "web",
    "database",
    "db",
    "relational",
    "datastore",
    "service",
    "platform",
    "hosting",
    "server",
    "runtime",
    "language",
    "system",
    "engine",
}


@dataclass(frozen=True)
class ConflictThresholds:
    """Configurable decision boundaries for deterministic conflict classification."""

    supersede_confidence_threshold: float = 0.65
    reject_confidence_threshold: float = 0.30
    reject_source_reliability_threshold: float = 0.45
    semantic_duplicate_threshold: float = 0.85


@dataclass(frozen=True)
class ClaimSnapshot:
    """Immutable view of an incoming normalized claim for pure classification."""

    canonical_entity: str
    attribute: str
    raw_value: str
    normalized_value: str
    previous_normalized_value: Optional[str]
    context_key: str
    valid_from: Optional[datetime]
    valid_to: Optional[datetime]
    temporal_precision: TemporalPrecision
    is_transition: bool
    certainty_level: CertaintyLevel
    hedging_phrases: List[str]
    effective_confidence: float
    source_reliability: float
    evidence_text: str
    reference_now: Optional[datetime] = None


@dataclass(frozen=True)
class MemorySnapshot:
    """Immutable view of an existing candidate memory for pure classification."""

    id: str
    attribute: str
    raw_value: str
    normalized_value: str
    context_key: str
    valid_from: Optional[datetime]
    valid_to: Optional[datetime]
    status: MemoryStatus
    verification_status: VerificationStatus
    confidence: float
    semantic_similarity: float = 0.0


@dataclass
class ClassificationDecision:
    """Deterministic classification output consumed by the DB state-transition layer."""

    resolution: ResolutionCategory
    resolution_state: ResolutionState
    detected_relationship: str
    target_memory_id: Optional[str] = None
    coexist_memory_ids: List[str] = field(default_factory=list)
    incoming_memory_status: Optional[MemoryStatus] = None
    incoming_verification_status: Optional[VerificationStatus] = None
    supersede_target_valid_to: Optional[datetime] = None
    rule_trace: List[str] = field(default_factory=list)
    reasoning_summary: str = ""


def _strip_generic_modifiers(text: str) -> str:
    tokens = [t for t in re.findall(r"[a-z0-9.]+", text.lower()) if t not in GENERIC_MODIFIER_WORDS]
    return " ".join(tokens)


def _extract_version_tokens(text: str) -> List[str]:
    return re.findall(r"\b\d+(?:\.\d+)*\b", text)


def are_values_equivalent(
    raw_a: str,
    norm_a: str,
    raw_b: str,
    norm_b: str,
    semantic_similarity: float = 0.0,
    semantic_threshold: float = 0.85,
) -> bool:
    """
    Determine whether two values represent the same underlying fact (e.g., 'Postgres DB' vs 'PostgreSQL')
    while strictly preventing distinct technologies ('Flask' vs 'FastAPI') or versions ('3.10' vs '3.12')
    from being merged as duplicates.
    """
    if norm_a == norm_b:
        return True

    stripped_a = _strip_generic_modifiers(norm_a)
    stripped_b = _strip_generic_modifiers(norm_b)
    if stripped_a and stripped_a == stripped_b:
        return True

    # Guard: differing explicit numbers/versions are NEVER equivalent
    nums_a = _extract_version_tokens(raw_a)
    nums_b = _extract_version_tokens(raw_b)
    if nums_a != nums_b:
        return False

    # High lexical similarity on stripped tokens + supporting semantic similarity
    if stripped_a and stripped_b:
        ratio = fuzz.token_sort_ratio(stripped_a, stripped_b)
        if ratio >= 92 or (ratio >= 82 and semantic_similarity >= semantic_threshold):
            return True

    return False


def _pick_primary_active_target(
    claim: ClaimSnapshot,
    same_context_active: List[MemorySnapshot],
) -> Optional[MemorySnapshot]:
    """Select the most relevant active memory in the same context."""
    if not same_context_active:
        return None
    if claim.previous_normalized_value:
        for mem in same_context_active:
            if mem.normalized_value == claim.previous_normalized_value:
                return mem
    return same_context_active[0]


def classify_conflict(
    claim: ClaimSnapshot,
    same_context_active: List[MemorySnapshot],
    other_context_active: List[MemorySnapshot],
    thresholds: Optional[ConflictThresholds] = None,
) -> ClassificationDecision:
    """
    Classify how an incoming claim relates to existing memories across all 7 outcomes:
    INSERT, DUPLICATE_MERGE, SUPERSEDE, COEXIST, CONTRADICT, REJECT, REVIEW.
    """
    cfg = thresholds or ConflictThresholds()
    trace: List[str] = []

    # Gate 1: Untrusted / invalid source, contradictory temporal bounds, or weak extraction -> REJECT
    if claim.valid_from is not None and claim.valid_to is not None:
        vf_utc = ensure_utc(claim.valid_from)
        vt_utc = ensure_utc(claim.valid_to)
        if vf_utc is not None and vt_utc is not None and vf_utc >= vt_utc:
            trace.extend(["GATE_1_CONTRADICTORY_TEMPORAL_INTERVAL", "OUTCOME_REJECT"])
            return ClassificationDecision(
                resolution=ResolutionCategory.REJECT,
                resolution_state=ResolutionState.AUTO_RESOLVED,
                detected_relationship="CONTRADICTORY_TEMPORAL_INTERVAL",
                target_memory_id=same_context_active[0].id if same_context_active else None,
                incoming_memory_status=None,
                incoming_verification_status=VerificationStatus.REFUTED,
                rule_trace=trace,
                reasoning_summary=(
                    f"Rejected claim '{claim.raw_value}': contradictory temporal interval "
                    f"valid_from ({vf_utc.date().isoformat()}) >= valid_to ({vt_utc.date().isoformat()})."
                ),
            )

    if claim.source_reliability < cfg.reject_source_reliability_threshold:
        trace.extend(["GATE_1_SOURCE_RELIABILITY_LOW", "OUTCOME_REJECT"])
        return ClassificationDecision(
            resolution=ResolutionCategory.REJECT,
            resolution_state=ResolutionState.AUTO_RESOLVED,
            detected_relationship="UNRELIABLE_SOURCE",
            target_memory_id=same_context_active[0].id if same_context_active else None,
            incoming_memory_status=None,
            incoming_verification_status=VerificationStatus.REFUTED,
            rule_trace=trace,
            reasoning_summary=(
                f"Rejected claim '{claim.raw_value}' for {claim.canonical_entity}.{claim.attribute}: "
                f"source reliability ({claim.source_reliability:.2f}) is below threshold "
                f"({cfg.reject_source_reliability_threshold:.2f})."
            ),
        )

    if (
        claim.certainty_level != CertaintyLevel.UNCERTAIN
        and claim.effective_confidence < cfg.reject_confidence_threshold
    ):
        trace.extend(["GATE_1_CONFIDENCE_BELOW_REJECT_FLOOR", "OUTCOME_REJECT"])
        return ClassificationDecision(
            resolution=ResolutionCategory.REJECT,
            resolution_state=ResolutionState.AUTO_RESOLVED,
            detected_relationship="LOW_CONFIDENCE_UNSUPPORTED",
            target_memory_id=same_context_active[0].id if same_context_active else None,
            incoming_memory_status=None,
            incoming_verification_status=VerificationStatus.REFUTED,
            rule_trace=trace,
            reasoning_summary=(
                f"Rejected claim '{claim.raw_value}': effective confidence "
                f"({claim.effective_confidence:.2f}) is below minimum floor ({cfg.reject_confidence_threshold:.2f})."
            ),
        )

    # Gate 2: Exact or paraphrased duplicate within overlapping same-context active memories -> DUPLICATE_MERGE
    for mem in same_context_active:
        if not intervals_overlap(mem.valid_from, mem.valid_to, claim.valid_from, claim.valid_to):
            continue
        if are_values_equivalent(
            claim.raw_value,
            claim.normalized_value,
            mem.raw_value,
            mem.normalized_value,
            semantic_similarity=mem.semantic_similarity,
            semantic_threshold=cfg.semantic_duplicate_threshold,
        ):
            trace.extend(["SAME_ENTITY_ATTR_CONTEXT", "TEMPORAL_OVERLAP", "VALUE_EQUIVALENT", "OUTCOME_DUPLICATE_MERGE"])
            return ClassificationDecision(
                resolution=ResolutionCategory.DUPLICATE_MERGE,
                resolution_state=ResolutionState.AUTO_RESOLVED,
                detected_relationship="SAME_FACT",
                target_memory_id=mem.id,
                incoming_memory_status=None,
                rule_trace=trace,
                reasoning_summary=(
                    f"Merged incoming claim '{claim.raw_value}' into existing active memory '{mem.raw_value}' "
                    f"({claim.context_key}); added corroborating provenance without creating a duplicate."
                ),
            )

    # Gate 3: Hedged / uncertain / adversarial claims NEVER overwrite or establish authoritative CURRENT truth -> REVIEW
    if claim.certainty_level == CertaintyLevel.UNCERTAIN:
        target = _pick_primary_active_target(claim, same_context_active)
        if any(p in {"PROMPT_INJECTION_ATTEMPT", "UNSUPPORTED_AUTHORITY_SPOOF"} for p in claim.hedging_phrases):
            trace.append("ADVERSARIAL_INPUT_GUARDED")
        trace.extend(["HEDGING_OR_UNCERTAIN_CLAIM", "PRESERVE_EXISTING_CONFIRMED", "OUTCOME_REVIEW"])
        if target is not None:
            reason = (
                f"Preserved active memory '{target.raw_value}' and placed '{claim.raw_value}' into REVIEW: "
                f"hedging detected ({', '.join(claim.hedging_phrases) or 'uncertain'}) with effective confidence "
                f"{claim.effective_confidence:.2f} below authoritative threshold ({cfg.supersede_confidence_threshold:.2f})."
            )
            rel = "HEDGED_CONTRADICTION"
        else:
            reason = (
                f"Placed novel claim '{claim.raw_value}' into REVIEW instead of confirming as CURRENT: "
                f"hedging detected ({', '.join(claim.hedging_phrases) or 'uncertain'})."
            )
            rel = "UNCERTAIN_NEW_CLAIM"

        return ClassificationDecision(
            resolution=ResolutionCategory.REVIEW,
            resolution_state=ResolutionState.OPEN,
            detected_relationship=rel,
            target_memory_id=target.id if target else None,
            incoming_memory_status=MemoryStatus.PENDING_REVIEW,
            incoming_verification_status=VerificationStatus.UNVERIFIED,
            rule_trace=trace,
            reasoning_summary=reason,
        )

    # Gate 4: No active memory in this context -> check COEXIST vs historical non-overlap vs fresh INSERT
    if not same_context_active:
        if other_context_active:
            trace.extend(["SAME_ENTITY_ATTR", "DISTINCT_CONTEXT_KEY", "OUTCOME_COEXIST"])
            sibling_desc = ", ".join(f"{m.context_key}={m.raw_value}" for m in other_context_active[:3])
            return ClassificationDecision(
                resolution=ResolutionCategory.COEXIST,
                resolution_state=ResolutionState.AUTO_RESOLVED,
                detected_relationship="CONTEXT_VARIANT",
                target_memory_id=other_context_active[0].id,
                coexist_memory_ids=[m.id for m in other_context_active],
                incoming_memory_status=MemoryStatus.CURRENT,
                incoming_verification_status=(
                    VerificationStatus.CONFIRMED
                    if claim.effective_confidence >= cfg.supersede_confidence_threshold
                    else VerificationStatus.PROVISIONAL
                ),
                rule_trace=trace,
                reasoning_summary=(
                    f"Stored '{claim.raw_value}' under distinct context '{claim.context_key}' as COEXIST "
                    f"alongside existing memory ({sibling_desc}) without conflict."
                ),
            )

        is_future = claim.temporal_precision == TemporalPrecision.FUTURE
        is_bounded_past = claim.valid_to is not None and not is_future
        status = (
            MemoryStatus.PENDING_REVIEW
            if is_future
            else (MemoryStatus.HISTORICAL if is_bounded_past else MemoryStatus.CURRENT)
        )
        verif = (
            VerificationStatus.PROVISIONAL
            if is_future or claim.effective_confidence < cfg.supersede_confidence_threshold
            else VerificationStatus.CONFIRMED
        )
        trace.extend(["NO_CONFLICTING_CANDIDATES", "OUTCOME_INSERT"])
        return ClassificationDecision(
            resolution=ResolutionCategory.INSERT,
            resolution_state=ResolutionState.AUTO_RESOLVED,
            detected_relationship="NOVEL_FACT",
            incoming_memory_status=status,
            incoming_verification_status=verif,
            rule_trace=trace,
            reasoning_summary=(
                f"Inserted novel memory {claim.canonical_entity}.{claim.attribute}='{claim.raw_value}' "
                f"under {claim.context_key} with status {status.value}."
            ),
        )

    # Gate 5: Conflicting value within the SAME context
    target = _pick_primary_active_target(claim, same_context_active)
    assert target is not None

    # 5a: Bounded past historical claim (valid_to already ended) or non-overlapping interval -> INSERT as HISTORICAL
    claim_vt = ensure_utc(claim.valid_to)
    ref_now = ensure_utc(claim.reference_now)
    is_closed_past = claim_vt is not None and (ref_now is None or claim_vt <= ref_now)
    if is_closed_past or not intervals_overlap(target.valid_from, target.valid_to, claim.valid_from, claim.valid_to):
        trace.extend(["SAME_ENTITY_ATTR_CONTEXT", "NON_OVERLAPPING_OR_CLOSED_PAST_INTERVAL", "OUTCOME_INSERT_HISTORICAL"])
        return ClassificationDecision(
            resolution=ResolutionCategory.INSERT,
            resolution_state=ResolutionState.AUTO_RESOLVED,
            detected_relationship="NON_OVERLAPPING_HISTORICAL",
            target_memory_id=target.id,
            incoming_memory_status=MemoryStatus.HISTORICAL,
            incoming_verification_status=VerificationStatus.CONFIRMED,
            rule_trace=trace,
            reasoning_summary=(
                f"Inserted closed/non-overlapping historical fact '{claim.raw_value}' as HISTORICAL "
                f"without altering active memory '{target.raw_value}'."
            ),
        )

    # 5b: Future-dated transition should not invalidate present fact before effective date -> REVIEW
    if claim.temporal_precision == TemporalPrecision.FUTURE:
        trace.extend(["SAME_ENTITY_ATTR_CONTEXT", "FUTURE_DATED_CLAIM", "OUTCOME_REVIEW"])
        return ClassificationDecision(
            resolution=ResolutionCategory.REVIEW,
            resolution_state=ResolutionState.OPEN,
            detected_relationship="FUTURE_TRANSITION",
            target_memory_id=target.id,
            incoming_memory_status=MemoryStatus.PENDING_REVIEW,
            incoming_verification_status=VerificationStatus.PROVISIONAL,
            rule_trace=trace,
            reasoning_summary=(
                f"Preserved current memory '{target.raw_value}' and queued future-dated claim '{claim.raw_value}' "
                f"for review/activation on {claim.valid_from.date().isoformat() if claim.valid_from else 'scheduled date'}."
            ),
        )

    # Prevent lower-reliability sources (e.g., chat=0.75) from auto-superseding high-confidence official facts
    if claim.source_reliability < 0.80 and target.confidence >= 0.80:
        trace.extend(["SAME_ENTITY_ATTR_CONTEXT", "SOURCE_AUTHORITY_INSUFFICIENT_TO_SUPERSEDE", "OUTCOME_REVIEW"])
        return ClassificationDecision(
            resolution=ResolutionCategory.REVIEW,
            resolution_state=ResolutionState.OPEN,
            detected_relationship="LOW_AUTHORITY_CONFLICT",
            target_memory_id=target.id,
            incoming_memory_status=MemoryStatus.PENDING_REVIEW,
            incoming_verification_status=VerificationStatus.UNVERIFIED,
            rule_trace=trace,
            reasoning_summary=(
                f"Preserved high-confidence memory '{target.raw_value}' ({target.confidence:.2f}) and routed "
                f"'{claim.raw_value}' to REVIEW: source reliability ({claim.source_reliability:.2f}) is too low "
                f"to automatically supersede confirmed truth."
            ),
        )

    # 5c: Authoritative temporal transition / explicit migration -> SUPERSEDE
    target_vf = ensure_utc(target.valid_from)
    claim_vf = ensure_utc(claim.valid_from)
    has_newer_explicit_date = claim_vf is not None and (target_vf is None or claim_vf > target_vf)
    explicit_prev_match = (
        claim.previous_normalized_value is not None
        and claim.previous_normalized_value == target.normalized_value
    )
    authoritative_correction = (
        claim.source_reliability >= 0.90
        and claim.effective_confidence > target.confidence + 0.05
    )

    if claim.effective_confidence >= cfg.supersede_confidence_threshold and (
        claim.is_transition or explicit_prev_match or (has_newer_explicit_date and claim.source_reliability >= 0.80) or authoritative_correction
    ):
        trace.extend([
            "SAME_ENTITY_ATTR_CONTEXT",
            "TEMPORAL_OVERLAP",
            "AUTHORITATIVE_TRANSITION",
            "OUTCOME_SUPERSEDE",
        ])
        return ClassificationDecision(
            resolution=ResolutionCategory.SUPERSEDE,
            resolution_state=ResolutionState.AUTO_RESOLVED,
            detected_relationship="TEMPORAL_MIGRATION" if (claim.is_transition or explicit_prev_match) else "AUTHORITATIVE_UPDATE",
            target_memory_id=target.id,
            incoming_memory_status=MemoryStatus.CURRENT,
            incoming_verification_status=VerificationStatus.CONFIRMED,
            supersede_target_valid_to=claim_vf,
            rule_trace=trace,
            reasoning_summary=(
                f"Superseded '{target.raw_value}' with '{claim.raw_value}' under {claim.context_key}; "
                f"preserved '{target.raw_value}' as HISTORICAL"
                + (f" ending {claim_vf.date().isoformat()}." if claim_vf else " (transition date unknown).")
            ),
        )

    # 5d: Weak-confidence conflicting claim -> REVIEW
    if claim.effective_confidence < cfg.supersede_confidence_threshold:
        trace.extend(["SAME_ENTITY_ATTR_CONTEXT", "LOW_AUTHORITY_CONFLICT", "OUTCOME_REVIEW"])
        return ClassificationDecision(
            resolution=ResolutionCategory.REVIEW,
            resolution_state=ResolutionState.OPEN,
            detected_relationship="LOW_CONFIDENCE_CONTRADICTION",
            target_memory_id=target.id,
            incoming_memory_status=MemoryStatus.PENDING_REVIEW,
            incoming_verification_status=VerificationStatus.UNVERIFIED,
            rule_trace=trace,
            reasoning_summary=(
                f"Preserved active memory '{target.raw_value}' and flagged '{claim.raw_value}' for REVIEW: "
                f"effective confidence ({claim.effective_confidence:.2f}) is insufficient to supersede confirmed truth."
            ),
        )

    # 5e: Confident peer statement contradicting without transition cues -> CONTRADICT (preserved unresolved)
    trace.extend(["SAME_ENTITY_ATTR_CONTEXT", "SIMULTANEOUS_CONFLICT_NO_TRANSITION", "OUTCOME_CONTRADICT"])
    return ClassificationDecision(
        resolution=ResolutionCategory.CONTRADICT,
        resolution_state=ResolutionState.OPEN,
        detected_relationship="DIRECT_CONTRADICTION",
        target_memory_id=target.id,
        incoming_memory_status=MemoryStatus.DISPUTED,
        incoming_verification_status=VerificationStatus.UNVERIFIED,
        rule_trace=trace,
        reasoning_summary=(
            f"Detected unresolved CONTRADICT between existing '{target.raw_value}' and incoming '{claim.raw_value}' "
            f"under {claim.context_key}: no explicit migration or temporal progression separates the claims."
        ),
    )

