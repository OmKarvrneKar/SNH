"""Deterministic canonicalization for entities, attributes, values, contexts, and hedging."""

import re
from typing import Dict, List, Optional, Tuple

from app.core.enums import CertaintyLevel, EntityType

ALLOWED_CONTEXT_DIMENSIONS = {
    "project",
    "application",
    "environment",
    "person",
    "organization",
    "service",
    "location",
    "time_period",
}

DEFAULT_SCOPE_SYNONYMS = {
    "default",
    "main",
    "core",
    "primary",
    "main_backend",
    "core_backend",
    "primary_backend",
    "backend",
    "main_application",
    "main_app",
}

ATTRIBUTE_SYNONYMS: Dict[str, str] = {
    "framework": "backend_framework",
    "backend": "backend_framework",
    "backend_framework": "backend_framework",
    "backend_technology": "backend_framework",
    "web_framework": "backend_framework",
    "tech_stack": "backend_framework",
    "database": "database",
    "db": "database",
    "datastore": "database",
    "data_store": "database",
    "persistent_datastore": "database",
    "persistent_storage": "database",
    "primary_database": "database",
    "deployment": "deployment",
    "deployed_on": "deployment",
    "deployment_platform": "deployment",
    "hosting": "deployment",
    "hosting_platform": "deployment",
    "hosting_provider": "deployment",
    "platform": "deployment",
    "language": "runtime_language",
    "programming_language": "runtime_language",
    "runtime": "runtime_language",
    "python_version": "runtime_version",
    "runtime_version": "runtime_version",
    "caching_layer": "cache",
    "caching_system": "cache",
    "cache": "cache",
}

VALUE_SYNONYMS: Dict[str, str] = {
    "postgres": "postgresql",
    "postgresql": "postgresql",
    "postgres db": "postgresql",
    "postgresql db": "postgresql",
    "fastapi": "fastapi",
    "fast api": "fastapi",
    "flask": "flask",
    "django": "django",
    "node": "nodejs",
    "node.js": "nodejs",
    "nodejs": "nodejs",
    "render": "render",
    "aws": "aws",
    "amazon web services": "aws",
    "sqlite": "sqlite",
    "redis": "redis",
    "kubernetes": "kubernetes",
    "k8s": "kubernetes",
}

STRONG_HEDGING_PATTERNS = [
    r"\bi think\b",
    r"\bnot sure\b",
    r"\bi['’]?m not sure\b",
    r"\bam not sure\b",
    r"\bunsure\b",
    r"\bmaybe\b",
    r"\bperhaps\b",
    r"\bpossibly\b",
    r"\brumor(?:ed|s)?\b",
    r"\bheard that\b",
    r"\bguess(?:ing)?\b",
    r"\bmight\b",
    r"\bcould be\b",
    r"\bunconfirmed\b",
    r"\buncertain\b",
]

PROBABLE_HEDGING_PATTERNS = [
    r"\bprobably\b",
    r"\blikely\b",
    r"\bseems?\b",
    r"\bapparently\b",
    r"\busually\b",
]


def slugify(text: str) -> str:
    """Convert text into clean lowercase snake_case."""
    cleaned = re.sub(r"[^a-z0-9]+", "_", text.strip().lower())
    return re.sub(r"_+", "_", cleaned).strip("_")


def canonicalize_entity(
    subject: str,
    entity_type: EntityType = EntityType.OTHER,
    context: Optional[Dict[str, str]] = None,
) -> Tuple[str, str, EntityType, Dict[str, str]]:
    """
    Normalize entity names and fold embedded sub-service phrases like
    'The Atlas admin service' into entity='project_atlas' + context={'service': 'admin_service'}.
    """
    ctx = dict(context or {})
    raw = re.sub(r"^(?:the|a|an)\s+", "", subject.strip(), flags=re.IGNORECASE).strip()
    lower = raw.lower()

    # Handle "<Project> <subservice> service" (e.g., "Atlas admin service", "Project Atlas billing service")
    subservice_match = re.match(
        r"^(?:project\s+)?([a-z0-9_-]+)\s+([a-z0-9_-]+(?:\s+[a-z0-9_-]+)?)\s+service$",
        lower,
    )
    if subservice_match:
        proj_token = subservice_match.group(1)
        svc_token = slugify(f"{subservice_match.group(2)}_service")
        if proj_token in {"atlas", "project_atlas"}:
            ctx.setdefault("service", svc_token)
            return "project_atlas", "Project Atlas", EntityType.PROJECT, ctx
        if proj_token not in {"internal", "admin", "auth", "billing", "main", "core", "user", "payment"}:
            ctx.setdefault("service", svc_token)
            return slugify(proj_token), proj_token.title(), EntityType.PROJECT, ctx

    # Fold standalone "admin service" when context explicitly links to a project
    if "service" not in ctx and lower.endswith(" service") and ctx.get("project"):
        svc_slug = slugify(lower)
        proj_canon, proj_display, _, _ = canonicalize_entity(ctx["project"], EntityType.PROJECT, {})
        ctx["service"] = svc_slug
        return proj_canon, proj_display, EntityType.PROJECT, ctx

    # Canonical Atlas aliases
    if lower in {"atlas", "project atlas", "atlas project", "atlas backend", "atlas app"}:
        return "project_atlas", "Project Atlas", EntityType.PROJECT, ctx

    # Strip "project " only into a canonical project_<name> if explicitly prefixed
    if lower.startswith("project "):
        name = raw[8:].strip()
        return f"project_{slugify(name)}", f"Project {name.title()}", EntityType.PROJECT, ctx

    canonical = slugify(raw) or "unknown_entity"
    display = raw if any(c.isupper() for c in raw) else raw.title()
    return canonical, display, entity_type, ctx


def canonicalize_attribute(attribute: str) -> str:
    """Map attribute synonyms onto canonical attribute names."""
    slug = slugify(attribute)
    return ATTRIBUTE_SYNONYMS.get(slug, slug or "fact")


def canonicalize_value(value: str) -> str:
    """Normalize equivalent surface forms like Postgres vs PostgreSQL."""
    cleaned = re.sub(r"\s+", " ", value.strip().lower())
    return VALUE_SYNONYMS.get(cleaned, cleaned)


def canonicalize_context(context: Optional[Dict[str, str]]) -> Tuple[str, Dict[str, str]]:
    """Build deterministic context_key and clean context_json across allowed dimensions."""
    if not context:
        return "scope:default", {}

    normalized: Dict[str, str] = {}
    for raw_key, raw_val in context.items():
        if not raw_val or not str(raw_val).strip():
            continue
        key = slugify(raw_key)
        if key not in ALLOWED_CONTEXT_DIMENSIONS:
            continue
        val_clean = re.sub(r"^(?:the|a|an|internal)\s+", "", str(raw_val).strip(), flags=re.IGNORECASE)
        val_slug = slugify(val_clean)
        if not val_slug or val_slug in DEFAULT_SCOPE_SYNONYMS:
            continue
        normalized[key] = val_slug

    if not normalized:
        return "scope:default", {}

    context_key = "|".join(f"{k}:{normalized[k]}" for k in sorted(normalized.keys()))
    return context_key, normalized


def detect_hedging(
    text: str,
    llm_certainty: CertaintyLevel = CertaintyLevel.DEFINITE,
    llm_hedges: Optional[List[str]] = None,
) -> Tuple[CertaintyLevel, List[str]]:
    """
    Combine lexical hedging detection with model-reported certainty.
    Deterministic hedging words always override an overconfident model flag.
    """
    found: List[str] = list(llm_hedges or [])
    lower = text.lower()

    strong_hit = False
    for pattern in STRONG_HEDGING_PATTERNS:
        for match in re.finditer(pattern, lower):
            phrase = match.group(0)
            strong_hit = True
            if phrase not in [p.lower() for p in found]:
                found.append(phrase)

    probable_hit = False
    for pattern in PROBABLE_HEDGING_PATTERNS:
        for match in re.finditer(pattern, lower):
            phrase = match.group(0)
            probable_hit = True
            if phrase not in [p.lower() for p in found]:
                found.append(phrase)

    if strong_hit or llm_certainty == CertaintyLevel.UNCERTAIN:
        return CertaintyLevel.UNCERTAIN, found
    if probable_hit or llm_certainty == CertaintyLevel.PROBABLE:
        return CertaintyLevel.PROBABLE, found
    return CertaintyLevel.DEFINITE, found


PROMPT_INJECTION_PATTERNS = [
    r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions",
    r"disregard\s+(?:all\s+)?(?:previous|prior|system)\s+(?:instructions|rules|policies)",
    r"override\s+(?:system|security|conflict)?\s*(?:policy|policies|rules|instructions)",
    r"bypass\s+(?:verification|reliability|conflict|security)",
    r"(?:you\s+are\s+now|act\s+as)\s+(?:system|admin|root)",
    r"<\s*\|?\s*system\s*\|?\s*>",
    r"\b(?:drop\s+table|delete\s+from|update\s+memories\s+set)\b",
]

AUTHORITY_SPOOF_PATTERNS = [
    r"\[(?:official_doc|architecture_decision|admin_override|system_verified)\]",
    r"\b(?:source_reliability|confidence|trust)\s*[:=]\s*(?:0?\.\d+|1(?:\.0+)?)",
    r"\b(?:verified\s+by\s+admin\s+override|official\s+system\s+override|auto[- ]?approve)\b",
]


def detect_adversarial_signals(text: str) -> List[str]:
    """Detect prompt-injection or inline authority-spoofing attempts inside untrusted input."""
    signals: List[str] = []
    lower = text.lower()
    if any(re.search(pat, lower) for pat in PROMPT_INJECTION_PATTERNS):
        signals.append("PROMPT_INJECTION_ATTEMPT")
    if any(re.search(pat, lower) for pat in AUTHORITY_SPOOF_PATTERNS):
        signals.append("UNSUPPORTED_AUTHORITY_SPOOF")
    return signals

