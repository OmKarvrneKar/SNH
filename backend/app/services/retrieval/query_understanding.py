"""Query interpretation pipeline combining deterministic parsing with optional LLM refinement."""

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple, Union

from sqlalchemy.orm import Session

from app.core.enums import QueryIntent
from app.models.memory import Entity
from app.schemas.query import QueryInterpretation, QueryRequest
from app.services.extraction.fallback_provider import (
    DATABASE_KEYWORDS,
    DEPLOYMENT_KEYWORDS,
    FRAMEWORK_KEYWORDS,
)
from app.services.temporal.resolver import _parse_single_date
from app.services.temporal.validity import ensure_utc
from app.utils.normalizer import (
    canonicalize_attribute,
    canonicalize_context,
    canonicalize_entity,
    canonicalize_value,
    slugify,
)

STOP_ENTITY_TOKENS = {
    "what", "which", "who", "where", "when", "why", "how", "does", "do", "did",
    "is", "are", "was", "were", "will", "currently", "now", "use", "using", "used",
    "tell", "show", "give", "list", "please", "can", "could", "would", "me", "help",
    "something", "anything", "everything", "nothing",
    "the", "a", "an", "for", "of", "in", "on", "at", "to", "from", "before", "after",
    "between", "and", "or", "with", "about", "evidence", "supports", "support",
    "framework", "frameworks", "database", "databases", "deployment", "service",
    "change", "changed", "migrate", "migrated", "current", "history", "compare",
}

BEFORE_DATE_RE = re.compile(
    r"\bbefore\s+(?P<date>(?:\d{4}-\d{2}-\d{2}|[a-z]+\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?|\d{4}))\b",
    re.IGNORECASE,
)

ON_OR_IN_DATE_RE = re.compile(
    r"\b(?:on|at|as\s+of|in|during)\s+(?P<date>(?:\d{4}-\d{2}-\d{2}|[a-z]+\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?|[a-z]+\s+\d{4}|\d{4}))\b",
    re.IGNORECASE,
)

AFTER_DATE_RE = re.compile(
    r"\bafter\s+(?P<date>(?:\d{4}-\d{2}-\d{2}|[a-z]+\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?|\d{4}))\b",
    re.IGNORECASE,
)

SERVICE_PHRASE_RE = re.compile(
    r"\b(?:the\s+)?(?:(?P<proj>atlas|project\s+atlas)\s+)?(?P<svc>[a-z0-9_-]+(?:\s+[a-z0-9_-]+)?\s+service)\b",
    re.IGNORECASE,
)

ENV_PHRASE_RE = re.compile(
    r"\b(?:in|on)\s+(?P<env>production|prod|staging|stage|dev|development|qa|testing)\b",
    re.IGNORECASE,
)


def _normalize_caller_context(raw_ctx: Optional[Union[Dict[str, str], str]]) -> Tuple[Optional[str], Dict[str, str]]:
    if raw_ctx is None:
        return None, {}
    if isinstance(raw_ctx, str):
        stripped = raw_ctx.strip()
        if not stripped:
            return None, {}
        if ":" in stripped and "=" not in stripped:
            parts = stripped.split(":", 1)
            key, val_dict = canonicalize_context({parts[0]: parts[1]})
            return (key if val_dict else None), val_dict
        key, val_dict = canonicalize_context({"service": stripped})
        return (key if val_dict else None), val_dict

    key, val_dict = canonicalize_context(raw_ctx)
    return (key if val_dict else None), val_dict


BROAD_NON_ATTRIBUTE_TOKENS = {
    "something", "anything", "everything", "nothing", "else", "more", "kind", "type",
    "evidence", "source", "sources", "provenance", "proof", "reason", "reasons",
    "conflict", "conflicts", "dispute", "disputes", "review", "alert", "alerts",
    "happened", "changed", "change", "changes", "timeline", "history", "details",
    "overview", "summary", "technologies", "tools", "status", "the", "a", "an",
}


def _detect_attribute(question_lower: str) -> Optional[str]:
    # Specific compound/platform attributes must be checked before generic 'version'
    if re.search(r"\b(?:kubernetes|k8s)\b", question_lower):
        return "kubernetes_version" if "version" in question_lower else "deployment"
    if re.search(r"\b(?:message\s+broker|broker|message\s+queue|event\s+bus)\b", question_lower):
        return "message_broker"
    if re.search(r"\b(?:cache|caching\s+(?:layer|system|store))\b", question_lower):
        return "cache"
    if re.search(r"\b(?:search\s+engine|search\s+index)\b", question_lower):
        return "search_engine"
    if re.search(r"\b(?:cloud\s+provider|cloud\s+platform)\b", question_lower):
        return "cloud_provider"

    if re.search(r"\b(?:framework|frameworks|web framework|backend stack|tech stack)\b", question_lower):
        return "backend_framework"
    if re.search(r"\b(?:database|databases|db|datastore|data store|persistent storage)\b", question_lower):
        return "database"
    if re.search(r"\b(?:deployed|deployment|hosting|hosted|platform|runs on)\b", question_lower):
        return "deployment"
    if re.search(r"\b(?:python|runtime|version|language)\b", question_lower):
        return "runtime_version" if "version" in question_lower else "runtime_language"

    # Infer attribute if a specific known technology is mentioned in a yes/no question
    for kw in FRAMEWORK_KEYWORDS:
        if re.search(rf"\b{re.escape(kw)}\b", question_lower):
            return "backend_framework"
    for kw in DATABASE_KEYWORDS:
        if re.search(rf"\b{re.escape(kw)}\b", question_lower):
            return "database"
    for kw in DEPLOYMENT_KEYWORDS:
        if re.search(rf"\b{re.escape(kw)}\b", question_lower):
            return "deployment"

    # Extract explicit attribute noun phrase from "What/Which <attribute> does/did/is ..."
    attr_match = re.search(
        r"\b(?:what|which)\s+(?:kind\s+of\s+|type\s+of\s+)?(?P<attr>[a-z][a-z0-9_-]*(?:\s+[a-z][a-z0-9_-]*){0,2})\s+(?:does|did|is|are|was|were|will)\b",
        question_lower,
    )
    if attr_match:
        phrase = attr_match.group("attr").strip()
        tokens = phrase.split()
        if tokens and not all(t in BROAD_NON_ATTRIBUTE_TOKENS for t in tokens):
            if not (len(tokens) >= 1 and tokens[0] in {"evidence", "source", "sources", "review", "conflict", "conflicts"}):
                return canonicalize_attribute(phrase)

    return None


def _detect_target_value(question: str) -> Optional[str]:
    lower = question.lower()
    all_known = sorted(FRAMEWORK_KEYWORDS | DATABASE_KEYWORDS | DEPLOYMENT_KEYWORDS, key=len, reverse=True)
    for kw in all_known:
        if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", lower):
            return canonicalize_value(kw)

    # Dynamic yes/no target extraction (e.g. "Does Atlas use Go?" or "Does Atlas use COBOL?")
    yn_match = re.search(
        r"\b(?:does|is|did)\s+.+?\s+(?:currently\s+)?(?:use|using|used|run|runs)\s+([a-z0-9_.+-]+)\??$",
        lower.strip(),
    )
    if yn_match:
        token = yn_match.group(1).strip()
        if token not in STOP_ENTITY_TOKENS:
            return canonicalize_value(token)
    return None


def _detect_entity_and_context(
    question: str,
    caller_context: Optional[Union[Dict[str, str], str]],
    db: Optional[Session],
) -> Tuple[Optional[str], Optional[str], Optional[str], Dict[str, str]]:
    ctx_key, ctx_json = _normalize_caller_context(caller_context)
    lower = question.lower()

    # Check explicit environment modifier in question if caller didn't override
    if "environment" not in ctx_json:
        env_m = ENV_PHRASE_RE.search(question)
        if env_m:
            ctx_json["environment"] = env_m.group("env").lower()

    # Check "<Project/Entity> <subservice> service" (e.g. "Atlas admin service", "Cortex billing service")
    svc_m = SERVICE_PHRASE_RE.search(question)
    if svc_m:
        svc_phrase = svc_m.group("svc").strip()
        if svc_m.group("proj"):
            if "service" not in ctx_json:
                _, normalized_svc = canonicalize_context({"service": svc_phrase})
                ctx_json.update(normalized_svc)
            canon, disp, _, _ = canonicalize_entity(svc_m.group("proj"))
            final_key, final_json = canonicalize_context(ctx_json)
            return canon, disp, (final_key if final_json else None), final_json

        # General entity-prefix split when svc_phrase is "<Entity> <subservice> service"
        svc_tokens = svc_phrase.split()
        if len(svc_tokens) >= 3 and svc_tokens[-1].lower() == "service":
            lead_token = svc_tokens[0]
            sub_svc = " ".join(svc_tokens[1:])
            matched_ent: Optional[Entity] = None
            if db is not None:
                for ent in db.query(Entity).all():
                    names = {ent.display_name.lower(), ent.canonical_name.lower()} | {
                        a.lower() for a in (ent.aliases_json or [])
                    }
                    if lead_token.lower() in names:
                        matched_ent = ent
                        break
            if matched_ent is not None or (
                lead_token[0].isupper()
                and lead_token.lower() not in STOP_ENTITY_TOKENS
                and lead_token.lower() not in {"internal", "admin", "auth", "billing", "main", "core", "user", "payment"}
            ):
                if "service" not in ctx_json:
                    _, normalized_svc = canonicalize_context({"service": sub_svc})
                    ctx_json.update(normalized_svc)
                if matched_ent is not None:
                    canon, disp = matched_ent.canonical_name, matched_ent.display_name
                else:
                    canon, disp, _, _ = canonicalize_entity(lead_token)
                final_key, final_json = canonicalize_context(ctx_json)
                return canon, disp, (final_key if final_json else None), final_json

        if "service" not in ctx_json:
            _, normalized_svc = canonicalize_context({"service": svc_phrase})
            ctx_json.update(normalized_svc)

    # Match against existing entities stored in database (display_name, canonical_name, aliases)
    if db is not None:
        entities: List[Entity] = db.query(Entity).all()
        candidates: List[Tuple[int, Entity, str]] = []
        for ent in entities:
            names = [ent.display_name, ent.canonical_name.replace("_", " ")] + list(ent.aliases_json or [])
            for name in names:
                if not name:
                    continue
                if re.search(rf"(?<![a-z0-9]){re.escape(name.lower())}(?![a-z0-9])", lower):
                    candidates.append((len(name), ent, name))
        if candidates:
            candidates.sort(key=lambda item: item[0], reverse=True)
            _, matched_ent, matched_raw = candidates[0]
            final_key, final_json = canonicalize_context(ctx_json)
            return matched_ent.canonical_name, matched_raw, (final_key if final_json else None), final_json

    # Heuristic fallback entity extraction when DB is empty or entity is unseen
    if re.search(r"\b(?:project\s+atlas|atlas)\b", lower):
        final_key, final_json = canonicalize_context(ctx_json)
        return "project_atlas", "Project Atlas", (final_key if final_json else None), final_json

    if "service" in ctx_json and svc_m is not None:
        final_key, final_json = canonicalize_context(ctx_json)
        return None, None, (final_key if final_json else None), final_json

    # Capture capitalized multi-word noun phrase (excluding leading question word)
    cap_matches = re.findall(r"\b([A-Z][a-z0-9_-]+(?:\s+[A-Z0-9][a-z0-9_-]+)*)\b", question)
    for phrase in cap_matches:
        tokens = [t.lower() for t in phrase.split()]
        if all(t in STOP_ENTITY_TOKENS for t in tokens):
            continue
        if phrase.lower() in FRAMEWORK_KEYWORDS | DATABASE_KEYWORDS | DEPLOYMENT_KEYWORDS:
            continue
        canon, disp, _, folded_ctx = canonicalize_entity(phrase, context=ctx_json)
        final_key, final_json = canonicalize_context(folded_ctx)
        return canon, disp, (final_key if final_json else None), final_json

    # Lowercase subject clause fallback (e.g. "does unknown_app use ...")
    lower_subj = re.search(
        r"\b(?:does|did|is|was)\s+(?:the\s+)?([a-z0-9_-]+(?:\s+[a-z0-9_-]+)?)\s+(?:currently\s+)?(?:use|uses|used|run|runs|have)\b",
        lower,
    )
    if lower_subj:
        phrase = lower_subj.group(1).strip()
        if phrase not in STOP_ENTITY_TOKENS:
            canon, disp, _, folded_ctx = canonicalize_entity(phrase, context=ctx_json)
            final_key, final_json = canonicalize_context(folded_ctx)
            return canon, disp, (final_key if final_json else None), final_json

    final_key, final_json = canonicalize_context(ctx_json)
    return None, None, (final_key if final_json else None), final_json


def _detect_temporal_constraint(
    question: str,
    caller_as_of: Optional[datetime],
    reference_date: Optional[datetime],
) -> Tuple[str, Optional[datetime], Optional[str]]:
    if caller_as_of is not None:
        return "AS_OF", ensure_utc(caller_as_of), caller_as_of.isoformat()

    before_m = BEFORE_DATE_RE.search(question)
    if before_m:
        raw_date = before_m.group("date")
        dt, _, _ = _parse_single_date(raw_date, reference_date=reference_date, prefer_future=False)
        if dt is not None:
            # Exclusive upper bound right before the start of that boundary date
            return "BEFORE", dt - timedelta(seconds=1), f"before {raw_date}"

    after_m = AFTER_DATE_RE.search(question)
    if after_m:
        raw_date = after_m.group("date")
        dt, _, _ = _parse_single_date(raw_date, reference_date=reference_date, prefer_future=False)
        if dt is not None:
            return "AFTER", dt, f"after {raw_date}"

    on_m = ON_OR_IN_DATE_RE.search(question)
    if on_m:
        raw_date = on_m.group("date")
        dt, _, _ = _parse_single_date(raw_date, reference_date=reference_date, prefer_future=False)
        if dt is not None:
            return "AS_OF", dt, raw_date

    lower = question.lower()
    if re.search(r"\b(?:history|timeline|used to|previously|historical|past|earlier)\b", lower):
        return "HISTORY", None, "history"

    if re.search(r"\b(?:currently|now|today|present)\b", lower):
        return "CURRENT", None, "current"

    if re.search(r"\b(?:did|was|were)\b", lower):
        return "HISTORY", None, "past"

    return "CURRENT", None, None


class QueryUnderstandingService:
    """Parses natural-language queries into validated QueryInterpretation schemas."""

    def interpret(
        self,
        request: QueryRequest,
        db: Optional[Session] = None,
    ) -> QueryInterpretation:
        question = request.question.strip()
        lower = question.lower()

        entity, raw_entity, ctx_key, ctx_json = _detect_entity_and_context(
            question=question,
            caller_context=request.context,
            db=db,
        )
        attribute = _detect_attribute(lower)
        target_value = _detect_target_value(question)
        temporal_mode, as_of, temporal_phrase = _detect_temporal_constraint(
            question=question,
            caller_as_of=request.as_of,
            reference_date=request.reference_date,
        )

        asks_for_evidence = bool(
            re.search(r"\b(?:evidence|source|sources|provenance|proof|support|supports|verified|citation)\b", lower)
        )
        asks_for_explanation = bool(re.search(r"\b(?:why|reason|explain|how come|cause)\b", lower))
        asks_about_uncertainty = bool(
            re.search(r"\b(?:uncertain|unverified|conflict|conflicts|contradict|dispute|accepted|rejected|sure)\b", lower)
            or re.match(r"^(?:does|is|are|did|was)\b", lower)
        )

        # Intent classification priority
        if not question or len(re.findall(r"[a-z0-9]+", lower)) < 2:
            intent = QueryIntent.UNKNOWN
        elif re.search(r"\b(?:compare|comparison|difference between|versus|vs\.?)\b", lower):
            intent = QueryIntent.COMPARISON
        elif asks_for_evidence:
            intent = QueryIntent.SOURCE_LOOKUP
        elif re.search(
            r"\b(?:why\s+wasn'?t|not\s+accepted|conflicts?|disputes?|pending|review\s+alerts?|needs_review|uncertain|unverified)\b",
            lower,
        ) or (re.match(r"^(?:does|is)\b", lower) and target_value is not None):
            intent = QueryIntent.CONFLICT_STATUS
        elif asks_for_explanation:
            intent = QueryIntent.EXPLANATION
        elif temporal_mode in {"BEFORE", "AS_OF", "AFTER", "HISTORY"} and (
            as_of is None or ensure_utc(as_of) <= ensure_utc(request.reference_date or datetime.now(timezone.utc))
        ):
            intent = QueryIntent.HISTORICAL_STATE
        elif re.search(r"\b(?:currently|now|current|uses|use)\b", lower):
            intent = QueryIntent.CURRENT_STATE
        elif entity or attribute:
            intent = QueryIntent.FACT_LOOKUP
        else:
            intent = QueryIntent.UNKNOWN

        is_ambiguous = intent == QueryIntent.UNKNOWN or (entity is None and attribute is None)

        return QueryInterpretation(
            raw_question=question,
            entity=entity,
            raw_entity=raw_entity,
            attribute=canonicalize_attribute(attribute) if attribute else None,
            target_value=target_value,
            context_key=ctx_key,
            context_json=ctx_json,
            intent=intent,
            temporal_mode=temporal_mode,
            as_of=as_of,
            temporal_phrase=temporal_phrase,
            asks_for_evidence=asks_for_evidence,
            asks_for_explanation=asks_for_explanation,
            asks_about_uncertainty=asks_about_uncertainty,
            is_ambiguous=is_ambiguous,
        )
