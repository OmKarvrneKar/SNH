"""API routes for dashboard summary, graph, timeline, demo dataset, and evaluation runs."""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy.orm import Session, joinedload

from app.api.routes.memories import get_ingestion_service
from app.api.serializers import serialize_memory
from app.core.enums import MemoryStatus, RelationType, ResolutionState
from app.core.security import enforce_llm_rate_limit, require_destructive_guard, require_mutation_guard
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
    ImpactAffectedMemoryOut,
    ImpactAnalysisOut,
    ImpactPreviewRequest,
    RecentActivityOut,
    TimelineEntryOut,
    TimelineResponseOut,
)
from app.schemas.memory import IngestRequest
from app.services.conflict_engine.dependency_tracker import collect_impact_traversal
from app.services.conflict_engine.ingestion import IngestionService
from app.services.temporal.validity import ensure_utc
from app.utils.normalizer import slugify

router = APIRouter(tags=["insights"])

DEMO_REFERENCE_DATE = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)
REPO_ROOT = Path(__file__).resolve().parents[4]
EVAL_DIR = REPO_ROOT / "evaluation"
LATEST_EVAL_PATH = EVAL_DIR / "results" / "milestone3_eval_latest.json"
LATEST_ADVANCED_EVAL_PATH = EVAL_DIR / "results" / "advanced_eval_latest.json"
FRESH_EVAL_FALLBACK_PATH = EVAL_DIR / "results" / "fresh_untouched_eval_fallback.json"
FRESH_EVAL_GEMINI_PATH = EVAL_DIR / "results" / "fresh_untouched_eval_gemini.json"
POST_FIX_FALLBACK_PATH = EVAL_DIR / "results" / "post_fix_fresh_regression_fallback.json"
POST_FIX_GEMINI_PATH = EVAL_DIR / "results" / "post_fix_fresh_regression_gemini.json"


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


def _load_disk_eval_with_meta(path: Path, extra_meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    mtime_iso = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat()
    payload: Dict[str, Any] = {
        "created_at": data.get("created_at") or mtime_iso,
        **data,
    }
    if extra_meta:
        payload.update(extra_meta)
    return payload


@router.get("/evaluations/latest")
def get_latest_evaluation(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Return the latest stored evaluation run (preferring newer disk artifact when DB row is older)."""
    latest_row = db.query(EvaluationRun).order_by(EvaluationRun.created_at.desc()).first()
    disk_data = (
        _load_disk_eval_with_meta(
            LATEST_EVAL_PATH,
            {
                "run_name": "milestone3_retrieval_eval",
                "provider_name": "sentence_transformers",
                "evaluation_kind": "development_benchmark",
            },
        )
        if LATEST_EVAL_PATH.exists()
        else None
    )

    if latest_row is not None:
        row_dt = ensure_utc(latest_row.created_at)
        if disk_data is not None:
            disk_dt = datetime.fromisoformat(str(disk_data["created_at"]).replace("Z", "+00:00"))
            if row_dt is None or disk_dt > row_dt:
                return disk_data
        return {
            "id": latest_row.id,
            "run_name": latest_row.run_name,
            "dataset_version": latest_row.dataset_version,
            "provider_name": latest_row.provider_name,
            "created_at": latest_row.created_at.isoformat(),
            **latest_row.metrics_json,
            "results": latest_row.results_json,
        }

    if disk_data is not None:
        return disk_data

    raise HTTPException(
        status_code=404,
        detail="No evaluation report found yet. Trigger POST /api/v1/evaluations/run first.",
    )


@router.post("/evaluations/run", dependencies=[Depends(require_destructive_guard)])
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


def _import_advanced_eval_runner():
    if str(EVAL_DIR) not in sys.path:
        sys.path.insert(0, str(EVAL_DIR))
    from run_advanced_evaluation import run_advanced_evaluation

    return run_advanced_evaluation


@router.get("/evaluations/advanced/latest")
def get_latest_advanced_evaluation(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Return the latest 72-case MemoryMesh vs Vector RAG regression report."""
    latest_row = (
        db.query(EvaluationRun)
        .filter(EvaluationRun.run_name == "snh_advanced_heldout_eval")
        .order_by(EvaluationRun.created_at.desc())
        .first()
    )
    disk_data = (
        _load_disk_eval_with_meta(
            LATEST_ADVANCED_EVAL_PATH,
            {
                "run_name": "snh_advanced_regression_eval",
                "evaluation_kind": "advanced_regression_benchmark",
            },
        )
        if LATEST_ADVANCED_EVAL_PATH.exists()
        else None
    )

    if latest_row is not None:
        row_dt = ensure_utc(latest_row.created_at)
        if disk_data is not None:
            disk_dt = datetime.fromisoformat(str(disk_data["created_at"]).replace("Z", "+00:00"))
            if row_dt is None or disk_dt > row_dt:
                return disk_data
        return {
            "id": latest_row.id,
            "run_name": latest_row.run_name,
            "dataset_version": latest_row.dataset_version,
            "provider_name": latest_row.provider_name,
            "created_at": latest_row.created_at.isoformat(),
            **latest_row.metrics_json,
            "results": latest_row.results_json,
        }

    if disk_data is not None:
        return disk_data

    raise HTTPException(
        status_code=404,
        detail="No advanced evaluation report found yet. Trigger POST /api/v1/evaluations/advanced/run first.",
    )


@router.get("/evaluations/fresh/latest")
def get_original_fresh_evaluation() -> Dict[str, Any]:
    """Return preserved original 28-case untouched benchmark + separate post-fix regression reference."""
    if not FRESH_EVAL_FALLBACK_PATH.exists():
        raise HTTPException(status_code=404, detail="Original 28-case fresh evaluation artifact not found.")
    payload = _load_disk_eval_with_meta(
        FRESH_EVAL_FALLBACK_PATH,
        {
            "evaluation_kind": "original_untouched",
            "run_label": "Original Untouched 28-Case Benchmark (Fallback + all-MiniLM-L6-v2)",
        },
    )
    if POST_FIX_FALLBACK_PATH.exists():
        payload["post_fix_regression"] = _load_disk_eval_with_meta(
            POST_FIX_FALLBACK_PATH,
            {"evaluation_kind": "post_fix_regression"},
        )
    return payload


@router.get("/evaluations/fresh-gemini/latest")
def get_original_fresh_gemini_evaluation() -> Dict[str, Any]:
    """Return preserved original 9-case untouched live Gemini comparison + separate post-fix regression reference."""
    if not FRESH_EVAL_GEMINI_PATH.exists():
        raise HTTPException(status_code=404, detail="Original 9-case live Gemini evaluation artifact not found.")
    payload = _load_disk_eval_with_meta(
        FRESH_EVAL_GEMINI_PATH,
        {
            "evaluation_kind": "original_untouched",
            "run_label": "Original Untouched 9-Case Live Gemini Comparison (gemini-2.5-flash + all-MiniLM-L6-v2)",
        },
    )
    if POST_FIX_GEMINI_PATH.exists():
        payload["post_fix_regression"] = _load_disk_eval_with_meta(
            POST_FIX_GEMINI_PATH,
            {"evaluation_kind": "post_fix_regression"},
        )
    return payload


@router.post(
    "/evaluations/advanced/run",
    dependencies=[Depends(require_destructive_guard), Depends(enforce_llm_rate_limit)],
)
def trigger_advanced_evaluation_run(
    embedding_backend: str = Query(default="sentence_transformers"),
    llm_mode: str = Query(default="fallback"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Run the 72-case held-out benchmark comparing MemoryMesh vs Conventional Vector RAG."""
    runner = _import_advanced_eval_runner()
    report = runner(embedding_backend=embedding_backend, llm_mode=llm_mode, save_report=(llm_mode == "fallback"))
    if report.get("status") == "skipped_no_credentials":
        return report

    run_record = EvaluationRun(
        run_name="snh_advanced_heldout_eval",
        dataset_version=report["dataset_version"],
        provider_name=f"{report['embedding_backend']}:{report['llm_mode']}",
        metrics_json={
            "embedding_backend": report["embedding_backend"],
            "llm_mode": report["llm_mode"],
            "dataset_size": report["dataset_size"],
            "memory_mesh": report["memory_mesh"],
            "baseline_vector_rag": report["baseline_vector_rag"],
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


@router.post("/demo/reset", response_model=DashboardSummaryOut, dependencies=[Depends(require_destructive_guard)])
def reset_demo_database(db: Session = Depends(get_db)) -> DashboardSummaryOut:
    """Clear all memory, source, entity, and conflict tables for a fresh demo."""
    _clear_memory_tables(db)
    return _build_dashboard_summary(db)


@router.post("/demo/load", response_model=DemoLoadResponse)
def load_project_atlas_demo(
    preserve_existing: bool = Query(default=False),
    x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key"),
    db: Session = Depends(get_db),
    service: IngestionService = Depends(get_ingestion_service),
) -> DemoLoadResponse:
    """Ingest the synthetic Project Atlas demonstration dataset through the real pipeline."""
    require_mutation_guard(x_admin_key=x_admin_key)
    if not preserve_existing:
        require_destructive_guard(x_admin_key=x_admin_key)
        _clear_memory_tables(db)

    demo_events = [
        ("Project Atlas used Bottle from 2024 to 2025.", "official_doc", "legacy_archive"),
        ("Project Atlas uses Flask with PostgreSQL. It is deployed on Render.", "architecture_decision", "adr_001"),
        ("On November 28, 2026, Project Atlas migrated from Flask to FastAPI.", "commit", "commit_20261128"),
        ("The Atlas admin service uses Django.", "user_statement", "eng_standup"),
        ("I think Project Atlas now uses Node.js, but I'm not sure.", "chat", "slack_random"),
        # Genuine same-entity, same-attribute, same-context overlapping-time framework contradiction
        ("The Atlas billing service uses Sanic.", "architecture_decision", "billing_adr_01"),
        ("The Atlas billing service uses Tornado.", "official_doc", "billing_spec_02"),
    ]

    ingest_results = []
    for text, source_type, source_name in demo_events:
        res = service.ingest(
            db,
            IngestRequest(
                text=text,
                source_type=source_type,  # type: ignore[arg-type]
                source_name=source_name,
                source_reference="synthetic_demo_dataset",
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


def _build_impact_response(
    db: Session,
    target_mem: Memory,
    max_hops: int,
    preview_proposed_value: Optional[str] = None,
) -> ImpactAnalysisOut:
    """Assemble bounded impact analysis and focused subgraph without mutating DB state."""
    supersedes_out = (
        db.query(MemoryRelationship)
        .filter(
            MemoryRelationship.source_memory_id == target_mem.id,
            MemoryRelationship.relation_type == RelationType.SUPERSEDES,
        )
        .first()
    )
    superseded_by_in = (
        db.query(MemoryRelationship)
        .filter(
            MemoryRelationship.target_memory_id == target_mem.id,
            MemoryRelationship.relation_type == RelationType.SUPERSEDES,
        )
        .first()
    )

    prev_mem: Optional[Memory] = db.get(Memory, supersedes_out.target_memory_id) if supersedes_out else None
    next_mem: Optional[Memory] = db.get(Memory, superseded_by_in.source_memory_id) if superseded_by_in else None

    if preview_proposed_value is not None:
        previous_value = target_mem.value
        previous_memory_id = target_mem.id
        new_value = preview_proposed_value
        new_memory_id = None
        seed_ids = [target_mem.id]
    elif prev_mem is not None:
        previous_value = prev_mem.value
        previous_memory_id = prev_mem.id
        new_value = target_mem.value
        new_memory_id = target_mem.id
        seed_ids = [target_mem.id, prev_mem.id]
    elif next_mem is not None:
        previous_value = target_mem.value
        previous_memory_id = target_mem.id
        new_value = next_mem.value
        new_memory_id = next_mem.id
        seed_ids = [target_mem.id, next_mem.id]
    else:
        previous_value = target_mem.value
        previous_memory_id = target_mem.id
        new_value = None
        new_memory_id = None
        seed_ids = [target_mem.id]

    hits, traversed_ids, truncated = collect_impact_traversal(
        db=db,
        seed_memory_ids=seed_ids,
        max_hops=max_hops,
        include_non_active=(preview_proposed_value is None),
    )

    affected_out: List[ImpactAffectedMemoryOut] = []
    for hit in hits:
        if preview_proposed_value is not None:
            prior_note = (
                " (currently also flagged NEEDS_REVIEW from an earlier upstream change)"
                if hit.memory.status == MemoryStatus.NEEDS_REVIEW
                else ""
            )
            reason = (
                f"Hypothetical preview (non-mutating): changing {target_mem.attribute} from '{target_mem.value}' "
                f"to '{preview_proposed_value}' would place '{hit.memory.value}' into NEEDS_REVIEW "
                f"via {' -> '.join(hit.dependency_path)}{prior_note}."
            )
            open_conflict_ref = None
        else:
            reason = hit.reason_for_review
            open_conflict_ref = hit.open_conflict_id
        affected_out.append(
            ImpactAffectedMemoryOut(
                memory=serialize_memory(hit.memory),
                hop_distance=hit.hop_distance,
                impact_type="DIRECT" if hit.hop_distance == 1 else "INDIRECT",
                dependency_path=hit.dependency_path,
                dependency_certainty=hit.dependency_certainty,
                reason_for_review=reason,
                open_conflict_id=open_conflict_ref,
            )
        )

    # Build focused subgraph with entity, seeds, impacted nodes, and provenance sources
    subgraph_ids = set(seed_ids) | traversed_ids
    sub_memories = (
        db.query(Memory)
        .options(
            joinedload(Memory.entity),
            joinedload(Memory.provenances).joinedload(MemoryProvenance.source),
        )
        .filter(Memory.id.in_(subgraph_ids))
        .all()
    )

    nodes: List[GraphNodeOut] = [
        GraphNodeOut(
            id=f"entity:{target_mem.entity.id}",
            node_type="entity",
            label=target_mem.entity.display_name,
            subtitle=target_mem.entity.entity_type.value,
            metadata={"canonical_name": target_mem.entity.canonical_name},
        )
    ]
    edges: List[GraphEdgeOut] = []
    seen_sources: Dict[str, Source] = {}

    for m in sub_memories:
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
                metadata={"memory_id": m.id, "evidence_text": m.evidence_text},
            )
        )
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
                        metadata={"source_id": src.id},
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

    sub_rels = (
        db.query(MemoryRelationship)
        .filter(
            MemoryRelationship.source_memory_id.in_(subgraph_ids),
            MemoryRelationship.target_memory_id.in_(subgraph_ids),
        )
        .all()
    )
    for rel in sub_rels:
        edges.append(
            GraphEdgeOut(
                id=f"edge:rel:{rel.id}",
                source=f"memory:{rel.source_memory_id}",
                target=f"memory:{rel.target_memory_id}",
                relation_type=rel.relation_type.value,
                metadata=dict(rel.metadata_json or {}),
            )
        )

    notes: List[str] = []
    if truncated:
        notes.append(f"Traversal stopped at bounded max_hops={max_hops}; deeper dependencies may exist.")
    if any(a.dependency_certainty == "UNVERIFIED" for a in affected_out):
        notes.append("One or more dependency edges/nodes are UNVERIFIED and are not treated as confirmed dependencies.")

    return ImpactAnalysisOut(
        changed_memory=serialize_memory(target_mem),
        previous_value=previous_value,
        previous_memory_id=previous_memory_id,
        new_value=new_value,
        new_memory_id=new_memory_id,
        max_hops=max_hops,
        direct_count=sum(1 for a in affected_out if a.impact_type == "DIRECT"),
        indirect_count=sum(1 for a in affected_out if a.impact_type == "INDIRECT"),
        affected_memories=affected_out,
        graph=GraphResponseOut(
            entities=[EntityOptionOut(canonical_name=target_mem.entity.canonical_name, display_name=target_mem.entity.display_name)],
            selected_entity=target_mem.entity.canonical_name,
            nodes=nodes,
            edges=edges,
        ),
        notes=notes,
    )


@router.get("/impact/{memory_id}", response_model=ImpactAnalysisOut)
def get_memory_impact_analysis(
    memory_id: str,
    max_hops: int = Query(default=4, ge=1, le=8),
    db: Session = Depends(get_db),
) -> ImpactAnalysisOut:
    """Analyze direct and bounded indirect downstream impact of a memory change."""
    target_mem = (
        db.query(Memory)
        .options(
            joinedload(Memory.entity),
            joinedload(Memory.provenances).joinedload(MemoryProvenance.source),
        )
        .filter(Memory.id == memory_id)
        .first()
    )
    if target_mem is None:
        raise HTTPException(status_code=404, detail=f"Memory '{memory_id}' not found.")
    return _build_impact_response(db=db, target_mem=target_mem, max_hops=max_hops)


@router.post("/impact/preview", response_model=ImpactAnalysisOut)
def preview_memory_impact(
    payload: ImpactPreviewRequest,
    db: Session = Depends(get_db),
) -> ImpactAnalysisOut:
    """Non-mutating preview of downstream memories that would enter NEEDS_REVIEW if a memory changed."""
    target_mem = (
        db.query(Memory)
        .options(
            joinedload(Memory.entity),
            joinedload(Memory.provenances).joinedload(MemoryProvenance.source),
        )
        .filter(Memory.id == payload.target_memory_id)
        .first()
    )
    if target_mem is None:
        raise HTTPException(status_code=404, detail=f"Memory '{payload.target_memory_id}' not found.")
    return _build_impact_response(
        db=db,
        target_mem=target_mem,
        max_hops=payload.max_hops,
        preview_proposed_value=payload.proposed_value,
    )
