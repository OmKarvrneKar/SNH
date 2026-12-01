"""Deterministic and semantic-assisted matcher for locating related existing memories."""

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from app.core.enums import MemoryStatus
from app.models.memory import Entity, Memory
from app.schemas.memory import NormalizedClaim
from app.services.retrieval.embedder import cosine_similarity
from app.utils.normalizer import slugify


ACTIVE_STATUSES = {MemoryStatus.CURRENT, MemoryStatus.NEEDS_REVIEW}
PENDING_STATUSES = {MemoryStatus.PENDING_REVIEW, MemoryStatus.DISPUTED}


@dataclass
class CandidateMatchSet:
    """Partitioned existing memories relevant to an incoming normalized claim."""

    entity: Optional[Entity]
    same_context_active: List[Memory] = field(default_factory=list)
    same_context_historical: List[Memory] = field(default_factory=list)
    same_context_pending: List[Memory] = field(default_factory=list)
    other_context_active: List[Memory] = field(default_factory=list)
    similarity_by_id: Dict[str, float] = field(default_factory=dict)
    matched_via: str = "none"


def find_entity_by_name_or_alias(
    db: Session,
    canonical_name: str,
    raw_subject: str,
) -> Optional[Entity]:
    """Locate an Entity deterministically via canonical_name first, then alias list."""
    exact = db.query(Entity).filter(Entity.canonical_name == canonical_name).first()
    if exact is not None:
        return exact

    raw_slug = slugify(raw_subject)
    for entity in db.query(Entity).all():
        alias_slugs = {slugify(a) for a in (entity.aliases_json or [])}
        if canonical_name in alias_slugs or raw_slug in alias_slugs:
            return entity
    return None


def find_candidate_memories(
    db: Session,
    claim: NormalizedClaim,
    claim_embedding: Optional[List[float]] = None,
    semantic_threshold: float = 0.78,
) -> CandidateMatchSet:
    """
    Match related memories deterministically by (entity, attribute, context) first,
    enriching with embedding cosine similarity as supporting evidence.
    """
    entity = find_entity_by_name_or_alias(db, claim.canonical_entity, claim.raw_subject)
    if entity is None:
        return CandidateMatchSet(entity=None)

    # 1. Deterministic attribute-level retrieval for this entity (excluding REJECTED)
    deterministic_rows = (
        db.query(Memory)
        .filter(
            Memory.entity_id == entity.id,
            Memory.attribute == claim.canonical_attribute,
            Memory.status != MemoryStatus.REJECTED,
        )
        .order_by(Memory.recorded_at.desc())
        .all()
    )

    seen_ids = {m.id for m in deterministic_rows}
    similarity_by_id: Dict[str, float] = {}
    if claim_embedding:
        for mem in deterministic_rows:
            if mem.embedding_json:
                similarity_by_id[mem.id] = cosine_similarity(claim_embedding, mem.embedding_json)

    # 2. Supporting semantic scan across other active memories of the same entity
    semantic_extra: List[Memory] = []
    if claim_embedding and not deterministic_rows:
        other_rows = (
            db.query(Memory)
            .filter(
                Memory.entity_id == entity.id,
                Memory.status.in_(list(ACTIVE_STATUSES)),
            )
            .all()
        )
        for mem in other_rows:
            if mem.id in seen_ids or not mem.embedding_json:
                continue
            sim = cosine_similarity(claim_embedding, mem.embedding_json)
            similarity_by_id[mem.id] = sim
            if sim >= semantic_threshold and mem.attribute == claim.canonical_attribute:
                semantic_extra.append(mem)
                seen_ids.add(mem.id)

    all_candidates = deterministic_rows + semantic_extra
    result = CandidateMatchSet(
        entity=entity,
        similarity_by_id=similarity_by_id,
        matched_via="deterministic" if deterministic_rows else ("semantic" if semantic_extra else "none"),
    )

    for mem in all_candidates:
        if mem.context_key == claim.context_key:
            if mem.status in ACTIVE_STATUSES:
                result.same_context_active.append(mem)
            elif mem.status == MemoryStatus.HISTORICAL:
                result.same_context_historical.append(mem)
            elif mem.status in PENDING_STATUSES:
                result.same_context_pending.append(mem)
        elif mem.status in ACTIVE_STATUSES:
            result.other_context_active.append(mem)

    return result

