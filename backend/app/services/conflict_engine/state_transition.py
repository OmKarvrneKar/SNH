"""Deterministic database state-transition executor separated from conflict classification."""

from datetime import datetime
from typing import List, Optional, Tuple

from sqlalchemy.orm import Session

from app.core.enums import (
    CertaintyLevel,
    EntityType,
    MemoryStatus,
    RelationType,
    ResolutionCategory,
    VerificationStatus,
)
from app.models.memory import (
    ConflictRecord,
    Entity,
    Memory,
    MemoryRelationship,
    Source,
)
from app.schemas.memory import NormalizedClaim
from app.services.conflict_engine.classifier import ClassificationDecision
from app.services.conflict_engine.dependency_tracker import (
    link_automatic_dependencies,
    propagate_supersession_dependencies,
)
from app.services.provenance.confidence import boost_corroborated_confidence
from app.services.provenance.tracker import (
    add_provenance_if_absent,
    has_source_identity_corroboration,
)


def get_or_create_entity(
    db: Session,
    canonical_name: str,
    display_name: str,
    entity_type: EntityType,
    alias: Optional[str] = None,
) -> Entity:
    """Fetch existing Entity by canonical_name or alias, or create a new Entity."""
    existing = db.query(Entity).filter(Entity.canonical_name == canonical_name).first()
    if existing is not None:
        aliases = list(existing.aliases_json or [])
        if alias and alias != existing.display_name and alias not in aliases:
            aliases.append(alias)
            existing.aliases_json = aliases
            db.flush()
        return existing

    aliases_init: List[str] = []
    if alias and alias != display_name:
        aliases_init.append(alias)

    entity = Entity(
        canonical_name=canonical_name,
        display_name=display_name,
        entity_type=entity_type,
        aliases_json=aliases_init,
    )
    db.add(entity)
    db.flush()
    return entity


def _create_memory_row(
    db: Session,
    entity: Entity,
    source: Source,
    claim: NormalizedClaim,
    embedding: List[float],
    status: MemoryStatus,
    verification_status: VerificationStatus,
    confidence: float,
    recorded_at: datetime,
) -> Memory:
    mem = Memory(
        entity_id=entity.id,
        attribute=claim.canonical_attribute,
        value=claim.raw_value,
        normalized_value=claim.canonical_value,
        summary_text=claim.summary_text,
        context_key=claim.context_key,
        context_json=claim.context_json,
        valid_from=claim.valid_from,
        valid_to=claim.valid_to,
        temporal_precision=claim.temporal_precision,
        recorded_at=recorded_at,
        status=status,
        verification_status=verification_status,
        confidence=confidence,
        certainty_level=claim.certainty_level,
        primary_source_id=source.id,
        evidence_text=claim.evidence_text,
        extraction_method=claim.extraction_method,
        embedding_json=embedding,
    )
    db.add(mem)
    db.flush()

    add_provenance_if_absent(
        db=db,
        memory_id=mem.id,
        source_id=source.id,
        evidence_text=claim.evidence_text,
        extraction_method=claim.extraction_method,
        extraction_confidence=claim.extraction_confidence,
        recorded_at=recorded_at,
    )
    return mem


def apply_classification_decision(
    db: Session,
    entity: Entity,
    source: Source,
    claim: NormalizedClaim,
    claim_embedding: List[float],
    decision: ClassificationDecision,
    effective_confidence: float,
    recorded_at: datetime,
    supersede_threshold: float = 0.65,
) -> Tuple[Optional[Memory], ConflictRecord]:
    """
    Apply a deterministic ClassificationDecision to the database without committing.
    The caller owns transaction commit/rollback so multi-claim inputs stay atomic.
    """
    resulting_memory: Optional[Memory] = None
    resolution = decision.resolution

    if resolution == ResolutionCategory.REJECT:
        # Rejected claims are never added to active memory; log full claim snapshot in ConflictRecord
        pass

    elif resolution == ResolutionCategory.DUPLICATE_MERGE:
        assert decision.target_memory_id is not None
        target = db.get(Memory, decision.target_memory_id)
        if target is None:
            raise ValueError(f"Target memory '{decision.target_memory_id}' not found for DUPLICATE_MERGE")

        already_same_source = has_source_identity_corroboration(
            db=db,
            memory_id=target.id,
            source_type=source.source_type,
            source_name=source.source_name,
        )
        added = add_provenance_if_absent(
            db=db,
            memory_id=target.id,
            source_id=source.id,
            evidence_text=claim.evidence_text,
            extraction_method=claim.extraction_method,
            extraction_confidence=claim.extraction_confidence,
            recorded_at=recorded_at,
        )
        if added and not already_same_source and claim.certainty_level != CertaintyLevel.UNCERTAIN:
            target.confidence = boost_corroborated_confidence(target.confidence, effective_confidence)
            if (
                target.verification_status == VerificationStatus.PROVISIONAL
                and target.confidence >= supersede_threshold
            ):
                target.verification_status = VerificationStatus.CONFIRMED
            db.flush()
        resulting_memory = target

    elif resolution == ResolutionCategory.INSERT:
        resulting_memory = _create_memory_row(
            db=db,
            entity=entity,
            source=source,
            claim=claim,
            embedding=claim_embedding,
            status=decision.incoming_memory_status or MemoryStatus.CURRENT,
            verification_status=decision.incoming_verification_status or VerificationStatus.CONFIRMED,
            confidence=effective_confidence,
            recorded_at=recorded_at,
        )
        link_automatic_dependencies(db, resulting_memory)

    elif resolution == ResolutionCategory.COEXIST:
        resulting_memory = _create_memory_row(
            db=db,
            entity=entity,
            source=source,
            claim=claim,
            embedding=claim_embedding,
            status=decision.incoming_memory_status or MemoryStatus.CURRENT,
            verification_status=decision.incoming_verification_status or VerificationStatus.CONFIRMED,
            confidence=effective_confidence,
            recorded_at=recorded_at,
        )
        for sibling_id in decision.coexist_memory_ids:
            db.add(
                MemoryRelationship(
                    source_memory_id=resulting_memory.id,
                    target_memory_id=sibling_id,
                    relation_type=RelationType.COEXISTS_WITH,
                    metadata_json={
                        "source_context": claim.context_key,
                    },
                )
            )
        db.flush()
        link_automatic_dependencies(db, resulting_memory)

    elif resolution == ResolutionCategory.SUPERSEDE:
        assert decision.target_memory_id is not None
        target = db.get(Memory, decision.target_memory_id)
        if target is None:
            raise ValueError(f"Target memory '{decision.target_memory_id}' not found for SUPERSEDE")

        # Preserve historical memory cleanly without deleting or overwriting its value
        target.status = MemoryStatus.HISTORICAL
        if decision.supersede_target_valid_to is not None:
            target.valid_to = decision.supersede_target_valid_to

        resulting_memory = _create_memory_row(
            db=db,
            entity=entity,
            source=source,
            claim=claim,
            embedding=claim_embedding,
            status=MemoryStatus.CURRENT,
            verification_status=decision.incoming_verification_status or VerificationStatus.CONFIRMED,
            confidence=effective_confidence,
            recorded_at=recorded_at,
        )
        db.add(
            MemoryRelationship(
                source_memory_id=resulting_memory.id,
                target_memory_id=target.id,
                relation_type=RelationType.SUPERSEDES,
                metadata_json={
                    "transition_date": (
                        decision.supersede_target_valid_to.isoformat()
                        if decision.supersede_target_valid_to
                        else None
                    ),
                    "previous_value": target.value,
                    "new_value": resulting_memory.value,
                },
            )
        )
        db.flush()
        propagate_supersession_dependencies(
            db=db,
            superseded_memory=target,
            replacement_memory=resulting_memory,
            source=source,
            recorded_at=recorded_at,
        )
        link_automatic_dependencies(db, resulting_memory)

    elif resolution in {ResolutionCategory.REVIEW, ResolutionCategory.CONTRADICT}:
        default_status = (
            MemoryStatus.PENDING_REVIEW
            if resolution == ResolutionCategory.REVIEW
            else MemoryStatus.DISPUTED
        )
        resulting_memory = _create_memory_row(
            db=db,
            entity=entity,
            source=source,
            claim=claim,
            embedding=claim_embedding,
            status=decision.incoming_memory_status or default_status,
            verification_status=decision.incoming_verification_status or VerificationStatus.UNVERIFIED,
            confidence=effective_confidence,
            recorded_at=recorded_at,
        )
        if decision.target_memory_id is not None:
            db.add(
                MemoryRelationship(
                    source_memory_id=resulting_memory.id,
                    target_memory_id=decision.target_memory_id,
                    relation_type=RelationType.CONFLICTS_WITH,
                    metadata_json={
                        "resolution": resolution.value,
                        "detected_relationship": decision.detected_relationship,
                    },
                )
            )
            db.flush()

    conflict_record = ConflictRecord(
        incoming_source_id=source.id,
        incoming_claim_json=claim.model_dump(mode="json"),
        existing_memory_id=decision.target_memory_id,
        incoming_memory_id=resulting_memory.id if resulting_memory else None,
        detected_relationship=decision.detected_relationship,
        resolution=resolution,
        resolution_state=decision.resolution_state,
        reasoning_summary=decision.reasoning_summary,
        rule_trace_json=decision.rule_trace,
        confidence=effective_confidence,
    )
    db.add(conflict_record)
    db.flush()
    return resulting_memory, conflict_record

