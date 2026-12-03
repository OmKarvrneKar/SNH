"""Evidence-grounded question answering with deterministic fallback and optional Gemini phrasing."""

import json
import logging
import re
from typing import Any, List, Optional

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.enums import AnswerStatus, MemoryStatus, QueryIntent, ResolutionState
from app.schemas.query import (
    ConflictSummaryOut,
    EvidenceItemOut,
    QueryInterpretation,
    QueryRequest,
    QueryResponse,
)
from app.services.retrieval.embedder import Embedder
from app.services.retrieval.query_understanding import QueryUnderstandingService
from app.services.retrieval.retriever import HybridRetriever, RetrievalBundle
from app.services.temporal.validity import ensure_utc
from app.utils.normalizer import canonicalize_value

logger = logging.getLogger(__name__)

CAUSAL_REASON_RE = re.compile(
    r"\b(?:because|due to|in order to|for better|to improve|motivation|reason was|caused by)\b",
    re.IGNORECASE,
)


class _GeminiQAResponse(BaseModel):
    answer: str
    reasoning_summary: str


QA_SYSTEM_PROMPT = """You are the grounded answer formulator for MemoryMesh.
Formulate a concise, factual answer using ONLY the provided JSON evidence, conflicts, and limitations.

STRICT RULES:
1. Cite memory IDs in brackets like [mem_id] when stating facts.
2. Never invent dates, sources, reasons, or facts not present in the provided evidence.
3. If an unverified or pending-review claim exists, explicitly state it is unverified and do not present it as confirmed.
4. If limitations note that a migration reason, start date, or historical interval is unknown or incomplete, state that explicitly.
5. Respect expected_status strictly: if expected_status is UNCERTAIN or CONFLICTING, clearly express uncertainty/conflict rather than claiming established certainty.
6. Keep generated explanation separate from observed evidence."""


def _fmt_date(dt) -> str:
    utc = ensure_utc(dt)
    return utc.date().isoformat() if utc else "unknown"


class GroundedQAService:
    """Runs Query Understanding -> Hybrid Retrieval -> Grounded Answer Synthesis."""

    def __init__(
        self,
        parser: Optional[QueryUnderstandingService] = None,
        retriever: Optional[HybridRetriever] = None,
        settings: Optional[Settings] = None,
        gemini_client: Optional[Any] = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._parser = parser or QueryUnderstandingService()
        self._retriever = retriever or HybridRetriever(
            embedder=Embedder.from_settings(self._settings),
            settings=self._settings,
        )
        self._gemini_client = gemini_client

    def answer_question(self, db: Session, request: QueryRequest) -> QueryResponse:
        interp = self._parser.interpret(request=request, db=db)
        bundle = self._retriever.retrieve(db=db, request=request, interp=interp)

        status, confidence, answer, reasoning, limitations = self._synthesize_deterministic(
            request=request,
            interp=interp,
            bundle=bundle,
        )

        # Optional Gemini natural-language formulation strictly constrained to retrieved bundle
        if self._settings.resolved_llm_provider == "gemini" and (
            bundle.primary_memories or bundle.target_conflict_memories or bundle.supporting_history
        ):
            refined = self._try_gemini_formulation(
                question=request.question,
                status=status,
                bundle=bundle,
                limitations=limitations,
            )
            if refined is not None:
                answer = refined.answer
                reasoning = refined.reasoning_summary
                lower_ans = answer.lower()
                if status == AnswerStatus.SUPPORTED and any(
                    phrase in lower_ans
                    for phrase in (
                        "does not contain information",
                        "does not contain any information",
                        "not contain information about",
                        "not contain any information",
                        "no information about",
                        "no information regarding",
                        "not recorded in the provided",
                    )
                ):
                    status = AnswerStatus.NOT_FOUND
                    confidence = 0.0

        answer, all_evidence = self._reconcile_citations_and_evidence(
            answer=answer,
            bundle=bundle,
            interp=interp,
        )
        return QueryResponse(
            answer=answer,
            status=status,
            intent=interp.intent,
            confidence=confidence,
            as_of=interp.as_of,
            evidence=all_evidence,
            conflicts=bundle.conflicts,
            sources=bundle.sources,
            reasoning_summary=reasoning,
            limitations=limitations,
            interpretation=interp,
        )

    @staticmethod
    def _reconcile_citations_and_evidence(
        answer: str,
        bundle: RetrievalBundle,
        interp: QueryInterpretation,
    ) -> tuple[str, List[EvidenceItemOut]]:
        """Guarantee every [uuid] cited in the answer exists in returned evidence and drop unbacked citations."""
        all_items: dict[str, EvidenceItemOut] = {}
        for pool in (
            bundle.primary_memories,
            bundle.other_context_memories,
            bundle.supporting_history,
            bundle.target_conflict_memories,
        ):
            for item in pool:
                all_items.setdefault(item.memory_id, item)

        seen = set()
        combined: List[EvidenceItemOut] = []

        if interp.intent == QueryIntent.COMPARISON:
            ordered_pools = [bundle.primary_memories, bundle.other_context_memories]
        elif interp.intent == QueryIntent.CONFLICT_STATUS:
            ordered_pools = [
                bundle.primary_memories,
                bundle.other_context_memories,
                bundle.target_conflict_memories,
            ]
        elif interp.intent == QueryIntent.EXPLANATION:
            ordered_pools = [bundle.primary_memories, bundle.supporting_history[:1]]
        else:
            ordered_pools = [
                bundle.primary_memories,
                bundle.other_context_memories if not interp.context_key else [],
                bundle.target_conflict_memories,
            ]

        for pool in ordered_pools:
            for item in pool:
                if item.memory_id not in seen:
                    seen.add(item.memory_id)
                    combined.append(item)

        uuid_pattern = re.compile(
            r"\[([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\]",
            re.IGNORECASE,
        )
        valid_lookup_lower = {k.lower(): k for k in all_items}

        def _replace_citation(match: re.Match[str]) -> str:
            raw_id = match.group(1)
            canonical_id = valid_lookup_lower.get(raw_id.lower())
            if canonical_id is None:
                return ""
            if canonical_id not in seen:
                seen.add(canonical_id)
                combined.append(all_items[canonical_id])
            return f"[{canonical_id}]"

        cleaned_answer = uuid_pattern.sub(_replace_citation, answer)
        cleaned_answer = re.sub(r"\s{2,}", " ", cleaned_answer).replace(" .", ".").strip()
        return cleaned_answer, combined

    def _synthesize_deterministic(
        self,
        request: QueryRequest,
        interp: QueryInterpretation,
        bundle: RetrievalBundle,
    ):
        limitations = list(bundle.limitations)

        # 1. Missing entity / no matches
        if bundle.entity_missing or (
            not bundle.primary_memories
            and not bundle.target_conflict_memories
            and not bundle.supporting_history
        ):
            msg = (
                limitations[0]
                if limitations
                else "No stored evidence answers this question."
            )
            return (
                AnswerStatus.NOT_FOUND,
                0.0,
                f"Insufficient evidence: {msg}",
                "No confirmed or relevant memories matched the query filters.",
                limitations or ["No matching stored memories were found."],
            )

        # 2. Future date unverified
        if bundle.future_date_unverified:
            date_str = interp.as_of.date().isoformat() if interp.as_of else "requested future date"
            if bundle.primary_memories:
                top = bundle.primary_memories[0]
                return (
                    AnswerStatus.UNCERTAIN,
                    round(top.confidence * 0.6, 4),
                    (
                        f"A scheduled/pending claim for {top.entity_display_name} mentions {top.value} "
                        f"starting {_fmt_date(top.valid_from)} [{top.memory_id}], but it remains {top.status.value} "
                        f"and is not confirmed for {date_str}."
                    ),
                    "Future-dated memory is provisional and not yet established truth.",
                    limitations,
                )
            baseline = f" Currently, {bundle.supporting_history[0].value} is active." if bundle.supporting_history else ""
            return (
                AnswerStatus.UNCERTAIN,
                0.0,
                f"Cannot verify what will be valid on {date_str}: no confirmed or scheduled transition exists for that future date.{baseline}",
                "Query targets a future date with no confirmed future-dated transition in memory.",
                limitations,
            )

        # 3. Ambiguous multiple sub-contexts (no default scope)
        if bundle.ambiguous_contexts:
            by_ctx = [f"{m.context_key}: {m.value} [{m.memory_id}]" for m in bundle.primary_memories]
            limitations.append("Multiple active contexts exist without a primary default scope; clarification needed.")
            return (
                AnswerStatus.AMBIGUOUS_CONTEXT,
                round(min(m.confidence for m in bundle.primary_memories), 4),
                (
                    f"Multiple contexts exist for {bundle.primary_memories[0].entity_display_name} "
                    f"{bundle.primary_memories[0].attribute}: " + "; ".join(by_ctx) + ". Please specify which context you mean."
                ),
                "Stored facts differ across distinct contexts and cannot be merged without clarification.",
                limitations,
            )

        # 4. Conflict / target-value verification queries (e.g. "Does Atlas use Node.js?" or "Why wasn't Node.js accepted?")
        if interp.intent == QueryIntent.CONFLICT_STATUS:
            return self._answer_conflict_status(interp, bundle, limitations)

        # 5. Explanation queries (e.g. "Why did Atlas change frameworks?")
        if interp.intent == QueryIntent.EXPLANATION:
            return self._answer_explanation(bundle, limitations)

        # 6. Provenance / Evidence queries (e.g. "What evidence supports the current Atlas framework?")
        if interp.intent == QueryIntent.SOURCE_LOOKUP:
            return self._answer_source_lookup(bundle, limitations)

        # 7. Historical / Point-in-time queries
        if interp.intent == QueryIntent.HISTORICAL_STATE:
            return self._answer_historical(interp, bundle, limitations)

        # 8. Comparison queries
        if interp.intent == QueryIntent.COMPARISON:
            all_active = bundle.primary_memories + bundle.other_context_memories
            if not all_active:
                return (
                    AnswerStatus.NOT_FOUND,
                    0.0,
                    "No active memories found to compare.",
                    "Comparison requires active memories across contexts.",
                    limitations,
                )
            parts = [f"{m.context_key}: {m.value} (status={m.status.value}, [{m.memory_id}])" for m in all_active]
            return (
                AnswerStatus.SUPPORTED,
                round(sum(m.confidence for m in all_active) / len(all_active), 4),
                f"Comparison across contexts for {all_active[0].entity_display_name}: " + "; ".join(parts) + ".",
                "Separated active memories by context_key without conflating distinct scopes.",
                limitations,
            )

        # 9. Current state / Fact lookup
        if not bundle.primary_memories:
            return (
                AnswerStatus.UNCERTAIN,
                0.0,
                "No confirmed active memory exists; only unverified or historical claims were found.",
                "Active confirmed memories are absent while unresolved/historical items exist.",
                limitations,
            )

        top = bundle.primary_memories[0]
        answer_parts = [
            f"{top.entity_display_name} ({top.context_key}) currently has {top.attribute} = {top.value} [{top.memory_id}]"
            + (f" (valid from {_fmt_date(top.valid_from)})." if top.valid_from else ".")
        ]

        # Disclose coexisting distinct contexts cleanly when unscoped query hits default scope
        if bundle.other_context_memories and not interp.context_key:
            others = ", ".join(f"{m.context_key}: {m.value} [{m.memory_id}]" for m in bundle.other_context_memories)
            answer_parts.append(f"Separately, distinct contexts record: {others}.")

        # Disclose NEEDS_REVIEW on active memory or unresolved/pending conflicts without elevating unverified claims
        open_conflicts = [c for c in bundle.conflicts if c.resolution_state == ResolutionState.OPEN]
        if top.status == MemoryStatus.NEEDS_REVIEW:
            dep_note = next(
                (c.reasoning_summary for c in open_conflicts if c.existing_memory_id == top.memory_id),
                "An upstream dependency changed, so this memory is marked NEEDS_REVIEW.",
            )
            answer_parts.append(f"Review status: {top.status.value} ({dep_note}).")
            limitations.append(f"Memory '{top.value}' is currently flagged NEEDS_REVIEW pending verification.")
        if bundle.target_conflict_memories or open_conflicts:
            conflict_vals = ", ".join(
                f"{m.value} ({m.status.value}, [{m.memory_id}])" for m in bundle.target_conflict_memories
            )
            if conflict_vals:
                answer_parts.append(
                    f"Note: an unresolved/unverified claim mentions {conflict_vals}, which is NOT confirmed as current truth."
                )
                limitations.append(f"Unresolved conflict/review item exists: {conflict_vals}.")

        if bundle.supporting_history:
            hist_vals = ", ".join(
                f"{m.value} (valid_to={_fmt_date(m.valid_to)})" for m in bundle.supporting_history[:2]
            )
            reasoning = f"Retrieved current memory {top.value} [{top.memory_id}] (confidence={top.confidence:.2f}), which supersedes historical memory ({hist_vals})."
        else:
            reasoning = f"Retrieved active memory {top.value} [{top.memory_id}] matching entity, context, and temporal validity."

        return (
            AnswerStatus.SUPPORTED,
            top.confidence,
            " ".join(answer_parts),
            reasoning,
            limitations,
        )

    def _answer_conflict_status(
        self,
        interp: QueryInterpretation,
        bundle: RetrievalBundle,
        limitations: List[str],
    ):
        target = interp.target_value
        established = bundle.primary_memories[0] if bundle.primary_memories else None

        # Check if target_value itself IS confirmed in primary or other context memories
        if target:
            for m in bundle.primary_memories:
                if canonicalize_value(m.value) == target:
                    return (
                        AnswerStatus.SUPPORTED,
                        m.confidence,
                        f"Yes, {m.entity_display_name} ({m.context_key}) is confirmed to use {m.value} [{m.memory_id}].",
                        f"Target value '{m.value}' matches an active {m.verification_status.value} memory.",
                        limitations,
                    )
            for m in bundle.other_context_memories:
                if canonicalize_value(m.value) == target:
                    est_note = (
                        f" (while {established.context_key} uses {established.value} [{established.memory_id}])"
                        if established
                        else ""
                    )
                    return (
                        AnswerStatus.SUPPORTED,
                        m.confidence,
                        f"Yes, under distinct context {m.context_key}, {m.entity_display_name} uses {m.value} [{m.memory_id}]{est_note}.",
                        f"Target value '{m.value}' is confirmed in context {m.context_key}.",
                        limitations,
                    )

            # Check unresolved conflicts / PENDING_REVIEW / DISPUTED claims matching target
            for m in bundle.target_conflict_memories:
                if canonicalize_value(m.value) == target:
                    est_phrase = (
                        f" Established current memory remains {established.value} [{established.memory_id}]."
                        if established
                        else ""
                    )
                    conflict_reason = ""
                    for c in bundle.conflicts:
                        if c.incoming_memory_id == m.memory_id:
                            conflict_reason = f" Reason: {c.reasoning_summary}"
                            break
                    limitations.append(
                        f"Claim '{m.value}' has status {m.status.value} ({m.verification_status.value}) and is not confirmed."
                    )
                    status = (
                        AnswerStatus.CONFLICTING
                        if m.status == MemoryStatus.DISPUTED
                        else AnswerStatus.UNCERTAIN
                    )
                    return (
                        status,
                        m.confidence,
                        (
                            f"No confirmed evidence establishes that {m.entity_display_name} uses {m.value}. "
                            f"An unverified claim for {m.value} [{m.memory_id}] exists with status {m.status.value} "
                            f"(evidence: \"{m.evidence_text}\").{est_phrase}{conflict_reason}"
                        ),
                        f"Preserved established state while disclosing unresolved {m.status.value} claim for {m.value}.",
                        limitations,
                    )

            # Check rejected ConflictRecords (never saved as active memories)
            for c in bundle.conflicts:
                if c.incoming_value and canonicalize_value(c.incoming_value) == target:
                    est_phrase = (
                        f" Established current memory remains {established.value} [{established.memory_id}]."
                        if established
                        else ""
                    )
                    limitations.append(f"Claim '{c.incoming_value}' was {c.resolution.value}: {c.reasoning_summary}")
                    return (
                        AnswerStatus.UNCERTAIN,
                        0.0,
                        f"No, {c.incoming_value} was not accepted ({c.resolution.value}). {c.reasoning_summary}{est_phrase}",
                        "Retrieved conflict audit record explaining why the incoming claim was not accepted.",
                        limitations,
                    )

            # Target value completely absent
            est_phrase = (
                f" Established current memory is {established.value} [{established.memory_id}]."
                if established
                else ""
            )
            limitations.append(f"No stored evidence mentions '{target}'.")
            return (
                AnswerStatus.NOT_FOUND,
                0.0,
                f"No stored evidence indicates that {interp.raw_entity or 'the entity'} uses {target}.{est_phrase}",
                "Target value does not appear in stored active, historical, or conflict memories.",
                limitations,
            )

        # General conflict status query without specific target value
        if bundle.target_conflict_memories or bundle.conflicts or (
            established is not None and established.status == MemoryStatus.NEEDS_REVIEW
        ):
            open_first = [c for c in bundle.conflicts if c.resolution_state == ResolutionState.OPEN]
            display_conflicts = open_first or bundle.conflicts
            conflict_desc = "; ".join(c.reasoning_summary for c in display_conflicts[:3])
            est_phrase = (
                f"Established memory is {established.value} (status={established.status.value}, [{established.memory_id}]). "
                if established
                else ""
            )
            return (
                AnswerStatus.CONFLICTING,
                established.confidence if established else 0.0,
                f"{est_phrase}Conflict audit records: {conflict_desc}",
                "Returned conflict audit history alongside current established state.",
                limitations,
            )

        return (
            AnswerStatus.SUPPORTED if established else AnswerStatus.NOT_FOUND,
            established.confidence if established else 0.0,
            f"No unresolved conflicts exist. Current established value is {established.value} [{established.memory_id}]."
            if established
            else "No memories or conflicts found.",
            "No open conflict records exist for this query.",
            limitations,
        )

    def _answer_explanation(self, bundle: RetrievalBundle, limitations: List[str]):
        # Check whether stored evidence or conflict records actually contain a causal rationale
        all_texts = [m.evidence_text for m in (bundle.primary_memories + bundle.supporting_history)]
        has_causal_reason = any(CAUSAL_REASON_RE.search(txt) for txt in all_texts)

        primary = bundle.primary_memories[0] if bundle.primary_memories else None
        hist = bundle.supporting_history[0] if bundle.supporting_history else None

        if has_causal_reason and primary:
            return (
                AnswerStatus.SUPPORTED,
                primary.confidence,
                f"Based on stored evidence [{primary.memory_id}]: \"{primary.evidence_text}\"",
                "Causal rationale found directly inside stored evidence text.",
                limitations,
            )

        # Explicitly avoid fabricating a reason when none was stored!
        observed_summary = ""
        if primary and hist:
            observed_summary = (
                f"Stored evidence records that {primary.entity_display_name} transitioned from "
                f"{hist.value} [{hist.memory_id}] to {primary.value} [{primary.memory_id}] "
                f"on {_fmt_date(primary.valid_from)} (evidence: \"{primary.evidence_text}\")."
            )
        elif primary:
            observed_summary = (
                f"Stored evidence records {primary.entity_display_name} {primary.attribute} = {primary.value} "
                f"[{primary.memory_id}] (\"{primary.evidence_text}\")."
            )

        limitations.append("The underlying reason or motivation for this change was not recorded in any stored source.")
        return (
            AnswerStatus.UNCERTAIN,
            round(primary.confidence * 0.7, 4) if primary else 0.0,
            f"The reason why the change occurred is unknown because no rationale was recorded in stored sources. {observed_summary}".strip(),
            "Prevented hallucination: distinguished documented transition event from unrecorded causal rationale.",
            limitations,
        )

    def _answer_source_lookup(self, bundle: RetrievalBundle, limitations: List[str]):
        targets = bundle.primary_memories or bundle.supporting_history
        if not targets:
            return (
                AnswerStatus.NOT_FOUND,
                0.0,
                "No supporting evidence found.",
                "No memories matched the evidence request.",
                limitations,
            )

        top = targets[0]
        source_details = ", ".join(
            f"{src.source_name} ({src.source_type.value}, reliability={src.reliability_score:.2f}, reported={_fmt_date(src.reported_at)})"
            for src in top.sources
        )
        return (
            AnswerStatus.SUPPORTED,
            top.confidence,
            (
                f"Memory [{top.memory_id}] ({top.entity_display_name} {top.attribute} = {top.value}, "
                f"confidence={top.confidence:.2f}, verification={top.verification_status.value}, "
                f"valid_from={_fmt_date(top.valid_from)}) is supported by evidence \"{top.evidence_text}\" "
                f"from source(s): {source_details}."
            ),
            "Returned full stored provenance chain, timestamps, reliability scores, and memory reference.",
            limitations,
        )

    def _answer_historical(
        self,
        interp: QueryInterpretation,
        bundle: RetrievalBundle,
        limitations: List[str],
    ):
        if not bundle.primary_memories:
            return (
                AnswerStatus.NOT_FOUND,
                0.0,
                "No historical memory matched the requested period.",
                "No stored memory interval covered the requested historical date.",
                limitations,
            )

        if interp.as_of is not None:
            top = bundle.primary_memories[0]
            if bundle.incomplete_historical_evidence:
                window_desc = f"valid_from=unknown, valid_to={_fmt_date(top.valid_to)}"
                return (
                    AnswerStatus.UNCERTAIN,
                    round(top.confidence * 0.5, 4),
                    (
                        f"Historical evidence is incomplete for {interp.as_of.date().isoformat()}: "
                        f"{top.entity_display_name} ({top.context_key}) used {top.value} [{top.memory_id}] "
                        f"prior to {_fmt_date(top.valid_to)} ({window_desc}), so its start date and validity "
                        f"specifically on {interp.as_of.date().isoformat()} cannot be confirmed."
                    ),
                    "Returned uncertainty because recorded historical memory has valid_from=null (avoiding start-date fabrication).",
                    limitations,
                )

            if interp.temporal_mode == "BEFORE" and len(bundle.primary_memories) > 1:
                segments = [
                    f"{m.value} [{m.memory_id}] (valid_from={_fmt_date(m.valid_from)}, valid_to={_fmt_date(m.valid_to)})"
                    for m in bundle.primary_memories
                ]
                return (
                    AnswerStatus.SUPPORTED,
                    top.confidence,
                    (
                        f"Prior to {interp.as_of.date().isoformat()}, {top.entity_display_name} ({top.context_key}) "
                        f"used " + "; earlier: ".join(segments) + "."
                    ),
                    f"Retrieved pre-cutoff and earlier disjoint historical intervals strictly before {interp.as_of.isoformat()}.",
                    limitations,
                )

            window_desc = f"valid_from={_fmt_date(top.valid_from)}, valid_to={_fmt_date(top.valid_to)}"
            return (
                AnswerStatus.SUPPORTED,
                top.confidence,
                (
                    f"Prior to / at {interp.as_of.date().isoformat()}, {top.entity_display_name} ({top.context_key}) "
                    f"used {top.value} [{top.memory_id}] (status={top.status.value}, {window_desc})."
                ),
                f"Filtered bi-temporal validity intervals [valid_from, valid_to) against {interp.as_of.isoformat()}.",
                limitations,
            )

        # Open timeline / history query
        steps = [
            f"{m.value} [{m.memory_id}] (status={m.status.value}, valid_from={_fmt_date(m.valid_from)}, valid_to={_fmt_date(m.valid_to)})"
            for m in bundle.primary_memories
        ]
        return (
            AnswerStatus.SUPPORTED,
            round(sum(m.confidence for m in bundle.primary_memories) / len(bundle.primary_memories), 4),
            f"Historical timeline for {bundle.primary_memories[0].entity_display_name}: " + " -> ".join(steps) + ".",
            "Ordered all non-rejected historical and active memories chronologically.",
            limitations,
        )

    def _try_gemini_formulation(
        self,
        question: str,
        status: AnswerStatus,
        bundle: RetrievalBundle,
        limitations: List[str],
    ) -> Optional[_GeminiQAResponse]:
        try:
            from google import genai
            from google.genai import types

            client = self._gemini_client or genai.Client(api_key=self._settings.gemini_api_key)
            payload = {
                "question": question,
                "expected_status": status.value,
                "primary_memories": [m.model_dump(mode="json") for m in bundle.primary_memories[:5]],
                "other_context_memories": [m.model_dump(mode="json") for m in bundle.other_context_memories[:3]],
                "supporting_history": [m.model_dump(mode="json") for m in bundle.supporting_history[:3]],
                "unresolved_or_conflict_memories": [m.model_dump(mode="json") for m in bundle.target_conflict_memories[:3]],
                "conflicts": [c.model_dump(mode="json") for c in bundle.conflicts[:5]],
                "limitations": limitations,
            }
            resp = client.models.generate_content(
                model=self._settings.gemini_model,
                contents=json.dumps(payload),
                config=types.GenerateContentConfig(
                    system_instruction=QA_SYSTEM_PROMPT,
                    temperature=0.0,
                    response_mime_type="application/json",
                    response_schema=_GeminiQAResponse,
                ),
            )
            raw = getattr(resp, "text", None)
            if not raw or not isinstance(raw, str):
                return None
            return _GeminiQAResponse.model_validate_json(raw)
        except Exception as exc:
            logger.warning("Gemini QA synthesis unavailable (%s); using deterministic grounded answer.", exc)
            return None

