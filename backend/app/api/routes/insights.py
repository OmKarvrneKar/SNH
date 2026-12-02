"""API routes for dashboard summary, graph, timeline, demo dataset, and evaluation runs."""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload

from app.api.routes.memories import get_ingestion_service
from app.core.enums import MemoryStatus, RelationType, ResolutionState
from app.database.session import get_db
from app.models.memory import (
    ConflictRecord,
    Entity,
    EvaluationRun,
    Memory,
    MemoryProvenance,
    MemoryRelationship,
    Source,
)
from app.schemas.insights import (
    DashboardSummaryOut,
    DemoLoadResponse,
    EntityOptionOut,
    GraphEdgeOut,
    GraphNodeOut,
    GraphResponseOut,
    RecentActivityOut,
    TimelineEntryOut,
    TimelineResponseOut,
)
from app.schemas.memory import IngestRequest
from app.services.conflict_engine.ingestion import IngestionService
from app.services.temporal.validity import ensure_utc
from app.utils.normalizer import slugify

router = APIRouter(tags=["insights"])

DEMO_REFERENCE_DATE = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)
REPO_ROOT = Path(__file__).resolve().parents[4]
EVAL_DIR = REPO_ROOT / "evaluation"
LATEST_EVAL_PATH = EVAL_DIR / "results" / "milestone3_eval_latest.json"


def _build_dashboard_summary(db: Session) -> DashboardSummaryOut:
    memories = db.query(Memory).options(joinedload(Memory.entity)).all()
    entities = db.query(Entity).order_by(Entity.display_name.asc()).all()
    sources_count = db.query(Source).count()
    open_conflicts = db.query(ConflictRecord).filter(ConflictRecord.resolution_state == ResolutionState.OPEN).count()
    recent_conflicts = db.query(ConflictRecord).order_by(ConflictRecord.created_at.desc()).limit(12).all()

    mem_by_id = {m.id: m for m in memories}
    recent_activity: List[RecentActivityOut] = []
    for rec in recent_conflicts:
        ex_m = mem_by_id.get(rec.existing_memory_id) if rec.existing_memory_id else None
        in_m = mem_by_id.get(rec.incoming_memory_id) if rec.incoming_memory_id else None
        claim = rec.incoming_claim_json or {}
        recent_activity.append(
            RecentActivityOut(
                conflict_id=rec.id,
                entity=claim.get("display_entity") or (in_m.entity.display_name if in_m else (ex_m.entity.display_name if ex_m else None)),
                attribute=claim.get("canonical_attribute") or (in_m.attribute if in_m else (ex_m.attribute if ex_m else None)),
                existing_value=ex_m.value if ex_m else None,
                incoming_value=in_m.value if in_m else claim.get("raw_value"),
                resolution=rec.resolution,
                resolution_state=rec.resolution_state,
                reasoning_summary=rec.reasoning_summary,
                confidence=rec.confidence,
                created_at=ensure_utc(rec.created_at) or rec.created_at,
            )
        )

    contexts = sorted({m.context_key for m in memories})
    return DashboardSummaryOut(
        total_memories=len(memories),
        active_memories=sum(1 for m in memories if m.status == MemoryStatus.CURRENT),
        historical_memories=sum(1 for m in memories if m.status == MemoryStatus.HISTORICAL),
        open_conflicts=open_conflicts,
        pending_review=sum(1 for m in memories if m.status in {MemoryStatus.PENDING_REVIEW, MemoryStatus.NEEDS_REVIEW}),
        disputed_memories=sum(1 for m in memories if m.status == MemoryStatus.DISPUTED),
        rejected_memories=sum(1 for m in memories if m.status == MemoryStatus.REJECTED),
        sources_count=sources_count,
        entities_count=len(entities),
        entities=[EntityOptionOut(canonical_name=e.canonical_name, display_name=e.display_name) for e in entities],
        contexts=contexts,
        recent_activity=recent_activity,
    )


@router.get("/dashboard/summary", response_model=DashboardSummaryOut)
def get_dashboard_summary(db: Session = Depends(get_db)) -> DashboardSummaryOut:
    """Return live aggregate metrics, entity/context options, and recent activity feed."""
    return _build_dashboard_summary(db)


@router.get("/graph", response_model=GraphResponseOut)
def get_memory_graph(
    entity: Optional[str] = Query(default=None),
    relation_type: Optional[RelationType] = Query(default=None),
    include_sources: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> GraphResponseOut:
    """Build an entity-focused knowledge, provenance, and conflict graph from stored records."""
    all_entities = db.query(Entity).order_by(Entity.display_name.asc()).all()
    entity_options = [EntityOptionOut(canonical_name=e.canonical_name, display_name=e.display_name) for e in all_entities]

    if not all_entities:
        return GraphResponseOut(entities=[], selected_entity=None, nodes=[], edges=[])

    target_slug = slugify(entity) if entity else None
    selected_entities = [e for e in all_entities if e.canonical_name == target_slug] if target_slug else [all_entities[0]]
    if target_slug and not selected_entities:
        return GraphResponseOut(entities=entity_options, selected_entity=target_slug, nodes=[], edges=[])

    selected_entity = selected_entities[0]
    memories = (
        db.query(Memory)
        .options(joinedload(Memory.provenances).joinedload(MemoryProvenance.source))
        .filter(Memory.entity_id == selected_entity.id)
        .order_by(Memory.recorded_at.asc())
        .all()
    )
    mem_ids = {m.id for m in memories}

    nodes: List[GraphNodeOut] = [
        GraphNodeOut(
            id=f"entity:{selected_entity.id}",
            node_type="entity",
            label=selected_entity.display_name,
            subtitle=selected_entity.entity_type.value,
            metadata={"canonical_name": selected_entity.canonical_name, "aliases": selected_entity.aliases_json},
        )
    ]
    edges: List[GraphEdgeOut] = []
    seen_sources: Dict[str, Source] = {}

    for m in memories:
        mem_node_id = f"memory:{m.id}"
        nodes.append(
            GraphNodeOut(
                id=mem_node_id,
                node_type="memory",
                label=f"{m.attribute}: {m.value}",
                subtitle=m.context_key,
                status=m.status.value,
                verification_status=m.verification_status.value,
                context_key=m.context_key,
                confidence=m.confidence,
                metadata={
                    "memory_id": m.id,
                    "valid_from": m.valid_from.isoformat() if m.valid_from else None,
                    "valid_to": m.valid_to.isoformat() if m.valid_to else None,
                    "evidence_text": m.evidence_text,
                },
            )
        )
        if relation_type is None:
            edges.append(
                GraphEdgeOut(
                    id=f"edge:entity:{selected_entity.id}:{m.id}",
                    source=f"entity:{selected_entity.id}",
                    target=mem_node_id,
                    relation_type="HAS_FACT",
                    metadata={"context_key": m.context_key},
                )
            )

        if include_sources and (relation_type is None or relation_type == RelationType.SUPPORTS):
            for prov in m.provenances:
                src = prov.source
                if src is None:
                    continue
                if src.id not in seen_sources:
                    seen_sources[src.id] = src
                    nodes.append(
                        GraphNodeOut(
                            id=f"source:{src.id}",
                            node_type="source",
                            label=src.source_name,
                            subtitle=src.source_type.value,
                            confidence=src.reliability_score,
                            metadata={"source_id": src.id, "reported_at": src.reported_at.isoformat()},
                        )
                    )
                edges.append(
                    GraphEdgeOut(
                        id=f"edge:prov:{prov.id}",
                        source=f"source:{src.id}",
                        target=mem_node_id,
                        relation_type=RelationType.SUPPORTS.value,
                        metadata={"evidence_text": prov.evidence_text},
                    )
                )

    if mem_ids:
        rel_query = db.query(MemoryRelationship).filter(
            MemoryRelationship.source_memory_id.in_(mem_ids),
            MemoryRelationship.target_memory_id.in_(mem_ids),
        )
        if relation_type is not None:
            rel_query = rel_query.filter(MemoryRelationship.relation_type == relation_type)

        for rel in rel_query.all():
            edges.append(
                GraphEdgeOut(
                    id=f"edge:rel:{rel.id}",
                    source=f"memory:{rel.source_memory_id}",
                    target=f"memory:{rel.target_memory_id}",
                    relation_type=rel.relation_type.value,
                    metadata=dict(rel.metadata_json or {}),
                )
            )

    return GraphResponseOut(
        entities=entity_options,
        selected_entity=selected_entity.canonical_name,
        nodes=nodes,
        edges=edges,
    )


@router.get("/timeline", response_model=TimelineResponseOut)
def get_timeline(
    entity: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> TimelineResponseOut:
    """Return chronological memory history, supersession links, and unresolved conflicts."""
    all_entities = db.query(Entity).order_by(Entity.display_name.asc()).all()
    entity_options = [EntityOptionOut(canonical_name=e.canonical_name, display_name=e.display_name) for e in all_entities]

    mem_query = db.query(Memory).options(
        joinedload(Memory.entity),
        joinedload(Memory.provenances),
    )
    if entity:
        mem_query = mem_query.join(Entity).filter(Entity.canonical_name == slugify(entity))

    memories = mem_query.all()
    mem_ids = {m.id for m in memories}

    supersedes_by_src: Dict[str, str] = {}
    superseded_by_tgt: Dict[str, str] = {}
    conflicts_by_mem: Dict[str, List[str]] = {}

    if mem_ids:
        rels = db.query(MemoryRelationship).filter(
            MemoryRelationship.relation_type == RelationType.SUPERSEDES,
            (MemoryRelationship.source_memory_id.in_(mem_ids))
            | (MemoryRelationship.target_memory_id.in_(mem_ids)),
        ).all()
        for rel in rels:
            supersedes_by_src[rel.source_memory_id] = rel.target_memory_id
            superseded_by_tgt[rel.target_memory_id] = rel.source_memory_id

        conflicts = db.query(ConflictRecord).filter(
            (ConflictRecord.existing_memory_id.in_(mem_ids))
            | (ConflictRecord.incoming_memory_id.in_(mem_ids))
        ).all()
        for c in conflicts:
            if c.existing_memory_id:
                conflicts_by_mem.setdefault(c.existing_memory_id, []).append(c.id)
            if c.incoming_memory_id:
                conflicts_by_mem.setdefault(c.incoming_memory_id, []).append(c.id)

    entries: List[TimelineEntryOut] = []
    for m in memories:
        vf = ensure_utc(m.valid_from)
        vt = ensure_utc(m.valid_to)
        rec_at = ensure_utc(m.recorded_at) or datetime.now(timezone.utc)
        sort_ts = vf or vt or rec_at
        entries.append(
            TimelineEntryOut(
                memory_id=m.id,
                entity=m.entity.canonical_name,
                entity_display_name=m.entity.display_name,
                attribute=m.attribute,
                value=m.value,
                context_key=m.context_key,
                status=m.status,
                verification_status=m.verification_status,
                confidence=m.confidence,
                valid_from=vf,
                valid_to=vt,
                temporal_precision=m.temporal_precision,
                recorded_at=rec_at,
                sort_timestamp=sort_ts,
                is_date_known=(vf is not None or vt is not None),
                evidence_text=m.evidence_text,
                sources_count=len(m.provenances),
                supersedes_memory_id=supersedes_by_src.get(m.id),
                superseded_by_memory_id=superseded_by_tgt.get(m.id),
                conflict_ids=conflicts_by_mem.get(m.id, []),
            )
        )

    entries.sort(key=lambda e: (e.sort_timestamp, ensure_utc(e.recorded_at) or e.sort_timestamp))
    return TimelineResponseOut(entities=entity_options, entries=entries)


def _import_eval_runner():
    if str(EVAL_DIR) not in sys.path:
        sys.path.insert(0, str(EVAL_DIR))
    from run_evaluation import run_retrieval_evaluation

    return run_retrieval_evaluation


@router.get("/evaluations/latest")
def get_latest_evaluation(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Return the latest stored evaluation run from DB or saved report JSON."""
    latest_row = db.query(EvaluationRun).order_by(EvaluationRun.created_at.desc()).first()
    if latest_row is not None:
        return {
            "id": latest_row.id,
            "run_name": latest_row.run_name,
            "dataset_version": latest_row.dataset_version,
            "provider_name": latest_row.provider_name,
            "created_at": latest_row.created_at.isoformat(),
            **latest_row.metrics_json,
            "results": latest_row.results_json,
        }

    if LATEST_EVAL_PATH.exists():
        return json.loads(LATEST_EVAL_PATH.read_text(encoding="utf-8"))

    raise HTTPException(
        status_code=404,
        detail="No evaluation report found yet. Trigger POST /api/v1/evaluations/run first.",
    )


@router.post("/evaluations/run")
def trigger_evaluation_run(
    embedding_backend: str = Query(default="sentence_transformers"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Run the controlled retrieval & QA evaluation suite and persist real results."""
    runner = _import_eval_runner()
    report = runner(embedding_backend=embedding_backend, save_report=True)

    run_record = EvaluationRun(
        run_name="milestone3_retrieval_eval",
        dataset_version=report["dataset_version"],
        provider_name=report["embedding_backend"],
        metrics_json={
            "dataset_size": report["dataset_size"],
            "passed_count": report["passed_count"],
            "failed_count": report["failed_count"],
            "metrics": report["metrics"],
            "category_breakdown": report["category_breakdown"],
            "failures": report["failures"],
            "limitations": report["limitations"],
        },
        results_json=report["results"],
    )
    db.add(run_record)
    db.commit()
    db.refresh(run_record)

    return {
        "id": run_record.id,
        "created_at": run_record.created_at.isoformat(),
        **report,
    }


def _clear_memory_tables(db: Session) -> None:
    db.query(ConflictRecord).delete()
    db.query(MemoryRelationship).delete()
    db.query(MemoryProvenance).delete()
    db.query(Memory).delete()
    db.query(Source).delete()
    db.query(Entity).delete()
    db.commit()


@router.post("/demo/reset", response_model=DashboardSummaryOut)
def reset_demo_database(db: Session = Depends(get_db)) -> DashboardSummaryOut:
    """Clear all memory, source, entity, and conflict tables for a fresh demo."""
    _clear_memory_tables(db)
    return _build_dashboard_summary(db)


@router.post("/demo/load", response_model=DemoLoadResponse)
def load_project_atlas_demo(
    db: Session = Depends(get_db),
    service: IngestionService = Depends(get_ingestion_service),
) -> DemoLoadResponse:
    """Reset memory tables and ingest the full Project Atlas demo dataset through the real pipeline."""
    _clear_memory_tables(db)

    demo_events = [
        ("Project Atlas used Bottle from 2024 to 2025.", "official_doc", "legacy_archive"),
        ("Project Atlas uses Flask with PostgreSQL. It is deployed on Render.", "architecture_decision", "adr_001"),
        ("On November 28, 2026, Project Atlas migrated from Flask to FastAPI.", "commit", "commit_20261128"),
        ("The Atlas admin service uses Django.", "user_statement", "eng_standup"),
        ("I think Project Atlas now uses Node.js, but I'm not sure.", "chat", "slack_random"),
    ]

    ingest_results = []
    for text, source_type, source_name in demo_events:
        res = service.ingest(
            db,
            IngestRequest(
                text=text,
                source_type=source_type,  # type: ignore[arg-type]
                source_name=source_name,
                reported_at=DEMO_REFERENCE_DATE,
                reference_date=DEMO_REFERENCE_DATE,
            ),
        )
        ingest_results.append(res)

    return DemoLoadResponse(
        status="loaded",
        events_ingested=len(ingest_results),
        summary=_build_dashboard_summary(db),
        ingest_results=ingest_results,
    )
