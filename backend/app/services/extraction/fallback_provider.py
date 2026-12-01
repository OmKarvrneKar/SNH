"""Deterministic rule-based fact extractor for offline tests and API fallback."""

import re
from typing import Dict, List, Optional, Tuple

from app.core.enums import CertaintyLevel, EntityType, TemporalPrecision
from app.schemas.memory import ExtractedClaim, ExtractionBatch
from app.utils.normalizer import detect_hedging

FRAMEWORK_KEYWORDS = {
    "flask", "fastapi", "fast api", "django", "node.js", "nodejs", "node",
    "express", "bottle", "spring", "spring boot", "rails", "laravel", "gin",
    "tornado", "sanic", "starlette", "next.js", "nextjs", "react", "vue",
}

DATABASE_KEYWORDS = {
    "postgresql", "postgres", "postgres db", "mysql", "sqlite", "mongodb",
    "redis", "mariadb", "dynamodb", "cassandra", "cockroachdb", "oracle",
}

DEPLOYMENT_KEYWORDS = {
    "render", "aws", "gcp", "azure", "heroku", "kubernetes", "k8s",
    "docker", "vercel", "netlify", "railway", "fly.io", "ec2",
}

DATE_PREFIX_RE = re.compile(
    r"^(?:on|since|from|in|during)\s+"
    r"(?P<date>(?:\d{4}-\d{2}-\d{2}|"
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
    r"\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?|"
    r"\d{1,2}(?:st|nd|rd|th)?\s+[a-z]+(?:,?\s+\d{4})?|"
    r"[a-z]+\s+\d{4}|\d{4}))"
    r"(?:\s*,|\s+)(?P<rest>.+)$",
    re.IGNORECASE,
)

DATE_SUFFIX_RE = re.compile(
    r"^(?P<head>.+?)\s+(?:on|since|from)\s+"
    r"(?P<date>(?:\d{4}-\d{2}-\d{2}|"
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
    r"\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?|"
    r"[a-z]+\s+\d{4}|\d{4}))\.?$",
    re.IGNORECASE,
)

HEDGING_PREFIX_RE = re.compile(
    r"^(?:i think(?:\s+that)?|maybe|perhaps|possibly|apparently|i heard(?:\s+that)?|rumor(?:\s+has it)?(?:\s+that)?)\s+",
    re.IGNORECASE,
)

HEDGING_SUFFIX_RE = re.compile(
    r",?\s*(?:but\s+i['’]?m\s+not\s+sure|but\s+not\s+sure|i['’]?m\s+not\s+sure|i\s+am\s+not\s+sure|maybe|perhaps|possibly)\.?$",
    re.IGNORECASE,
)

ENV_SUFFIX_RE = re.compile(
    r"\s+(?:in|on)\s+(?P<env>production|prod|staging|stage|dev|development|qa|testing)\b",
    re.IGNORECASE,
)

FOR_SERVICE_RE = re.compile(
    r"\s+(?:for|in)\s+(?:the\s+)?(?P<svc>[a-z0-9_-]+(?:\s+[a-z0-9_-]+)?\s+service)\b",
    re.IGNORECASE,
)


def _infer_attribute_for_value(value: str) -> str:
    lower = value.strip().lower()
    if lower in FRAMEWORK_KEYWORDS:
        return "backend_framework"
    if lower in DATABASE_KEYWORDS:
        return "database"
    if lower in DEPLOYMENT_KEYWORDS:
        return "deployment"
    if re.match(r"^(?:python|node|java|go|ruby|rust|php)\s*\d", lower):
        return "runtime_version"
    return "technology"


def _infer_entity_type(subject: str) -> EntityType:
    lower = subject.lower()
    if "project" in lower or lower == "atlas":
        return EntityType.PROJECT
    if "server" in lower:
        return EntityType.SERVER
    if "service" in lower:
        return EntityType.SERVICE
    return EntityType.OTHER


def _split_sentences(text: str) -> List[str]:
    """Split text on sentence boundaries without breaking tokens like Node.js or Python 3.12."""
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])|;\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def _split_compound_values(raw_value: str) -> List[str]:
    """Split multi-item technology clauses like 'Flask with PostgreSQL' or 'Flask and PostgreSQL'."""
    parts = re.split(r"\s+(?:with|and)\s+|,\s*(?:and\s+)?", raw_value.strip(), flags=re.IGNORECASE)
    return [p.strip().rstrip(".!?") for p in parts if p.strip()]


class FallbackExtractor:
    """Deterministic pattern-based extractor producing schema-validated atomic claims."""

    provider_name: str = "fallback"

    def extract_claims(
        self,
        text: str,
        context_hint: Optional[Dict[str, str]] = None,
    ) -> ExtractionBatch:
        cleaned_text = text.strip()
        if not cleaned_text:
            return ExtractionBatch(
                claims=[],
                is_ambiguous=True,
                ambiguity_reason="Input text is empty.",
            )

        claims: List[ExtractedClaim] = []
        last_subject: Optional[str] = None

        for sentence in _split_sentences(cleaned_text):
            extracted, subj = self._extract_sentence(sentence, last_subject, context_hint)
            if subj:
                last_subject = subj
            claims.extend(extracted)

        if not claims:
            return ExtractionBatch(
                claims=[],
                is_ambiguous=True,
                ambiguity_reason="No concrete entity-attribute-value fact could be extracted.",
            )

        return ExtractionBatch(claims=claims, is_ambiguous=False)

    def _extract_sentence(
        self,
        sentence: str,
        last_subject: Optional[str],
        context_hint: Optional[Dict[str, str]],
    ) -> Tuple[List[ExtractedClaim], Optional[str]]:
        evidence = sentence.strip()
        certainty, hedges = detect_hedging(evidence)
        base_conf = 0.45 if certainty == CertaintyLevel.UNCERTAIN else (0.72 if certainty == CertaintyLevel.PROBABLE else 0.88)

        # Ignore pure questions
        if evidence.endswith("?"):
            return [], None

        working = evidence.rstrip(".!?").strip()
        valid_from_raw: Optional[str] = None
        precision = TemporalPrecision.UNKNOWN

        # Peel leading temporal phrase: "On November 28, 2026, ..."
        prefix_match = DATE_PREFIX_RE.match(working)
        if prefix_match:
            valid_from_raw = prefix_match.group("date").strip()
            working = prefix_match.group("rest").strip()
            precision = TemporalPrecision.EXACT_DATE

        # Peel trailing temporal phrase: "... on November 28, 2026"
        if not valid_from_raw:
            suffix_match = DATE_SUFFIX_RE.match(working)
            if suffix_match:
                valid_from_raw = suffix_match.group("date").strip()
                working = suffix_match.group("head").strip()
                precision = TemporalPrecision.EXACT_DATE

        # Peel hedging wrapper phrases cleanly for structural parsing
        working = HEDGING_SUFFIX_RE.sub("", working).strip()
        working = HEDGING_PREFIX_RE.sub("", working).strip()

        # Extract context modifiers like "on staging" or "for the admin service"
        ctx: Dict[str, str] = dict(context_hint or {})
        env_match = ENV_SUFFIX_RE.search(working)
        if env_match:
            ctx["environment"] = env_match.group("env").lower()
            working = ENV_SUFFIX_RE.sub("", working).strip()

        svc_match = FOR_SERVICE_RE.search(working)
        if svc_match:
            ctx["service"] = svc_match.group("svc").strip()
            working = FOR_SERVICE_RE.sub("", working).strip()

        # Pattern 1: Explicit transition ("X migrated/switched/upgraded from A to B" or "X migrated to B")
        mig_from_to = re.match(
            r"^(?P<subj>.+?)\s+(?:has\s+|was\s+|will\s+)?(?:migrated|switched|upgraded|moved|transitioned|replaced\s+.+?\s+with)\s+"
            r"(?:from\s+(?P<old>.+?)\s+)?to\s+(?P<new>.+)$",
            working,
            re.IGNORECASE,
        )
        if mig_from_to:
            subj = self._resolve_subject(mig_from_to.group("subj"), last_subject)
            old_val = mig_from_to.group("old")
            new_val = mig_from_to.group("new").strip()
            attr = _infer_attribute_for_value(new_val)
            return [
                ExtractedClaim(
                    subject=subj,
                    entity_type=_infer_entity_type(subj),
                    attribute=attr,
                    value=new_val,
                    previous_value=old_val.strip() if old_val else None,
                    context=ctx,
                    valid_from_raw=valid_from_raw,
                    temporal_precision=precision,
                    is_transition=True,
                    certainty_level=certainty,
                    hedging_phrases=hedges,
                    evidence_text=evidence,
                    extraction_confidence=base_conf,
                )
            ], subj

        # Pattern 2: Deployment ("X is deployed on Y" / "X runs on Y")
        dep_match = re.match(
            r"^(?P<subj>.+?)\s+(?:is\s+deployed\s+on|runs\s+on|is\s+hosted\s+on)\s+(?P<val>.+)$",
            working,
            re.IGNORECASE,
        )
        if dep_match:
            subj = self._resolve_subject(dep_match.group("subj"), last_subject)
            val = dep_match.group("val").strip()
            return [
                ExtractedClaim(
                    subject=subj,
                    entity_type=_infer_entity_type(subj),
                    attribute="deployment",
                    value=val,
                    context=ctx,
                    valid_from_raw=valid_from_raw,
                    temporal_precision=precision,
                    certainty_level=certainty,
                    hedging_phrases=hedges,
                    evidence_text=evidence,
                    extraction_confidence=base_conf,
                )
            ], subj

        # Pattern 3: Explicit "<Subject>'s <attr> is <val>" or "<Subject> <attr>: <val>"
        attr_is_match = re.match(
            r"^(?P<subj>.+?)(?:'s|’s)\s+(?P<attr>[a-zA-Z0-9_\s]+?)\s+(?:is|was)\s+(?P<val>.+)$",
            working,
            re.IGNORECASE,
        )
        if attr_is_match:
            subj = self._resolve_subject(attr_is_match.group("subj"), last_subject)
            attr = attr_is_match.group("attr").strip()
            val = attr_is_match.group("val").strip()
            return [
                ExtractedClaim(
                    subject=subj,
                    entity_type=_infer_entity_type(subj),
                    attribute=attr,
                    value=val,
                    context=ctx,
                    valid_from_raw=valid_from_raw,
                    temporal_precision=precision,
                    certainty_level=certainty,
                    hedging_phrases=hedges,
                    evidence_text=evidence,
                    extraction_confidence=base_conf,
                )
            ], subj

        # Pattern 4: "<Subject> [now/still/currently] uses/used/relies on <vals>"
        uses_match = re.match(
            r"^(?P<subj>.+?)\s+(?:(?:still|now|currently|also)\s+)*(?:uses?|used|is\s+using|runs)\s+(?P<vals>.+)$",
            working,
            re.IGNORECASE,
        )
        if uses_match:
            subj = self._resolve_subject(uses_match.group("subj"), last_subject)
            raw_vals = uses_match.group("vals").strip()
            items = _split_compound_values(raw_vals)
            # Reject vague/ambiguous non-specific values
            vague_tokens = {"something", "stuff", "things", "it", "another tool", "something else"}
            if not items or all(item.lower() in vague_tokens for item in items):
                return [], subj

            results: List[ExtractedClaim] = []
            for item in items:
                results.append(
                    ExtractedClaim(
                        subject=subj,
                        entity_type=_infer_entity_type(subj),
                        attribute=_infer_attribute_for_value(item),
                        value=item,
                        context=ctx,
                        valid_from_raw=valid_from_raw,
                        temporal_precision=precision,
                        certainty_level=certainty,
                        hedging_phrases=hedges,
                        evidence_text=evidence,
                        extraction_confidence=base_conf,
                    )
                )
            return results, subj

        return [], None

    @staticmethod
    def _resolve_subject(raw_subject: str, last_subject: Optional[str]) -> str:
        cleaned = raw_subject.strip()
        if cleaned.lower() in {"it", "this", "the project", "the system", "they"} and last_subject:
            return last_subject
        return cleaned

