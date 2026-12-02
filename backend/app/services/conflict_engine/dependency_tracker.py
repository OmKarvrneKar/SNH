"""Downstream DEPENDS_ON edge linking and NEEDS_REVIEW propagation upon supersession."""

from collections import deque
from datetime import datetime
from typing import Dict, List, Set

from sqlalchemy.orm import Session

from app.core.enums import (
    MemoryStatus,
    RelationType,
    ResolutionCategory,
    ResolutionState,
)
from app.models.memory import (
    ConflictRecord,
    Memory,
    MemoryRelationship,
    Source,
)


# Downstream attribute -> upstream attributes it depends on within the same entity/context
ATTRIBUTE_DEPENDENCIES: Dict[str, Set[str]] = {
    "deployment": {"backend_framework", "runtime_version", "runtime_language"},
    "backend_framework": {"runtime_language", "runtime_version"},
    "cache": {"backend_framework"},
}

ACTIVE_DEPENDENCY_STATUSES = {MemoryStatus.CURRENT, MemoryStatus.NEEDS_REVIEW}


def add_dependency_edge_if_absent(
    db: Session,
    dependent_memory_id: str,
    upstream_memory_id: str,
    metadata: Dict[str, object] | None = None,
) -> bool:
    """Create a DEPENDS_ON edge (dependent -> upstream) if one does not already exist."""
    if dependent_memory_id == upstream_memory_id:
        return False

    existing = (
        db.query(MemoryRelationship)
        .filter(
            MemoryRelationship.source_memory_id == dependent_memory_id,
            MemoryRelationship.target_memory_id == upstream_memory_id,
            MemoryRelationship.relation_type == RelationType.DEPENDS_ON,
        )
        .first()
    )
    if existing is not None:
        return False

    db.add(
        MemoryRelationship(
            source_memory_id=dependent_memory_id,
            target_memory_id=upstream_memory_id,
            relation_type=RelationType.DEPENDS_ON,
            metadata_json=metadata or {},
        )
    )
    db.flush()
    return True


def link_automatic_dependencies(db: Session, memory: Memory) -> List[MemoryRelationship]:
    """
    Order-independently create DEPENDS_ON edges when a CURRENT memory is stored.
    Matches active memories on the same entity in compatible contexts.
    """
    if memory.status not in ACTIVE_DEPENDENCY_STATUSES:
        return []

    entity_active = (
        db.query(Memory)
        .filter(
            Memory.entity_id == memory.entity_id,
            Memory.id != memory.id,
            Memory.status.in_(list(ACTIVE_DEPENDENCY_STATUSES)),
        )
        .all()
    )

    def _compatible_context(mem_a: Memory, mem_b: Memory) -> bool:
        return (
            mem_a.context_key == mem_b.context_key
            or mem_a.context_key == "scope:default"
            or mem_b.context_key == "scope:default"
        )

    created: List[MemoryRelationship] = []
    upstream_attrs = ATTRIBUTE_DEPENDENCIES.get(memory.attribute, set())

    for other in entity_active:
        if not _compatible_context(memory, other):
            continue

        # Case 1: Newly inserted memory depends on `other`
        if other.attribute in upstream_attrs:
            if add_dependency_edge_if_absent(
                db,
                dependent_memory_id=memory.id,
                upstream_memory_id=other.id,
                metadata={"rule": "automatic_attribute_dependency", "upstream_attribute": other.attribute},
            ):
                rel = (
                    db.query(MemoryRelationship)
                    .filter(
                        MemoryRelationship.source_memory_id == memory.id,
                        MemoryRelationship.target_memory_id == other.id,
                        MemoryRelationship.relation_type == RelationType.DEPENDS_ON,
                    )
                    .first()
                )
                if rel:
                    created.append(rel)

        # Case 2: Existing `other` memory depends on newly inserted `memory`
        other_upstreams = ATTRIBUTE_DEPENDENCIES.get(other.attribute, set())
        if memory.attribute in other_upstreams:
            if add_dependency_edge_if_absent(
                db,
                dependent_memory_id=other.id,
                upstream_memory_id=memory.id,
                metadata={"rule": "automatic_attribute_dependency", "upstream_attribute": memory.attribute},
            ):
                rel = (
                    db.query(MemoryRelationship)
                    .filter(
                        MemoryRelationship.source_memory_id == other.id,
                        MemoryRelationship.target_memory_id == memory.id,
                        MemoryRelationship.relation_type == RelationType.DEPENDS_ON,
                    )
                    .first()
                )
                if rel:
                    created.append(rel)

    return created


def propagate_supersession_dependencies(
    db: Session,
    superseded_memory: Memory,
    replacement_memory: Memory,
    source: Source,
    recorded_at: datetime,
) -> List[Memory]:
    """
    Traverse DEPENDS_ON edges pointing to `superseded_memory` (with cycle safety)
    and transition affected active downstream memories to NEEDS_REVIEW while preserving
    all historical values and provenance.
    """
    visited: Set[str] = {superseded_memory.id, replacement_memory.id}
    queue: deque[str] = deque([superseded_memory.id])
    flagged: List[Memory] = []

    while queue:
        upstream_id = queue.popleft()
        incoming_deps = (
            db.query(MemoryRelationship)
            .filter(
                MemoryRelationship.target_memory_id == upstream_id,
                MemoryRelationship.relation_type == RelationType.DEPENDS_ON,
            )
            .all()
        )
        for rel in incoming_deps:
            dep_id = rel.source_memory_id
            if dep_id in visited:
                continue
            visited.add(dep_id)

            dep_mem = db.get(Memory, dep_id)
            if dep_mem is None or dep_mem.status not in ACTIVE_DEPENDENCY_STATUSES:
                continue

            queue.append(dep_mem.id)

            # Transition CURRENT -> NEEDS_REVIEW without modifying value, dates, or provenance
            if dep_mem.status == MemoryStatus.CURRENT:
                dep_mem.status = MemoryStatus.NEEDS_REVIEW
                dep_mem.updated_at = recorded_at

            # Also link downstream memory to the new replacement upstream memory for visibility
            if upstream_id == superseded_memory.id:
                add_dependency_edge_if_absent(
                    db,
                    dependent_memory_id=dep_mem.id,
                    upstream_memory_id=replacement_memory.id,
                    metadata={
                        "rule": "propagated_after_supersession",
                        "previous_upstream_id": superseded_memory.id,
                    },
                )

            db.add(
                ConflictRecord(
                    incoming_source_id=source.id,
                    incoming_claim_json={
                        "display_entity": dep_mem.entity.display_name,
                        "canonical_entity": dep_mem.entity.canonical_name,
                        "canonical_attribute": dep_mem.attribute,
                        "raw_value": f"Review '{dep_mem.value}' after {superseded_memory.attribute} change",
                        "context_key": dep_mem.context_key,
                        "evidence_text": dep_mem.evidence_text,
                    },
                    existing_memory_id=dep_mem.id,
                    incoming_memory_id=None,
                    detected_relationship="UPSTREAM_DEPENDENCY_CHANGED",
                    resolution=ResolutionCategory.REVIEW,
                    resolution_state=ResolutionState.OPEN,
                    reasoning_summary=(
                        f"Marked {dep_mem.entity.display_name}.{dep_mem.attribute}='{dep_mem.value}' as NEEDS_REVIEW: "
                        f"upstream dependency {superseded_memory.attribute} changed from '{superseded_memory.value}' "
                        f"to '{replacement_memory.value}'."
                    ),
                    rule_trace_json=[
                        "DEPENDS_ON_TRAVERSAL",
                        "UPSTREAM_SUPERSEDED",
                        "DOWNSTREAM_NEEDS_REVIEW",
                    ],
                    confidence=dep_mem.confidence,
                )
            )
            flagged.append(dep_mem)

    if flagged:
        db.flush()
    return flagged

