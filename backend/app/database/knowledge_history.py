"""Record immutable knowledge snapshots in the same transaction as memory writes."""

from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Engine, Index, String, delete, event, inspect, select, true
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, joinedload, mapped_column

from app.database.session import ReplaySession
from app.models.memory import Entity, Memory
from app.services.temporal.validity import ensure_utc


class KnowledgeBase(DeclarativeBase):
    """Additive schema used by the SQLite application, separate from Arena databases."""


class KnowledgeCoverage(KnowledgeBase):
    __tablename__ = "knowledge_coverage"

    id: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class KnowledgeRevision(KnowledgeBase):
    __tablename__ = "knowledge_revisions"
    __table_args__ = (Index("ix_knowledge_revision_lookup", "entity", "captured_at", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    entity: Mapped[str] = mapped_column(String(255))
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    claims: Mapped[list[dict]] = mapped_column(JSON)


def _clock(db: Session) -> datetime:
    # Only the isolated synthetic walkthrough injects a simulated capture clock.
    clock = db.info.get("knowledge_clock", lambda: datetime.now(timezone.utc))
    return ensure_utc(clock())


def _append_revisions(db: Session, entity_ids: set[str], captured_at: datetime) -> None:
    if not entity_ids:
        return

    entities = db.scalars(select(Entity).where(Entity.id.in_(entity_ids))).all()
    revisions = {
        entity.id: KnowledgeRevision(entity=entity.canonical_name, captured_at=captured_at, claims=[])
        for entity in entities
    }
    memories = db.scalars(
        select(Memory)
        .where(Memory.entity_id.in_(revisions))
        .options(joinedload(Memory.primary_source))
        .order_by(Memory.id)
    )
    for memory in memories:
        source = memory.primary_source
        revisions[memory.entity_id].claims.append({
            "memory_id": memory.id,
            "attribute": memory.attribute,
            "context_key": memory.context_key,
            "value": memory.value,
            "normalized_value": memory.normalized_value,
            "status": memory.status.value,
            "verification_status": memory.verification_status.value,
            "valid_from": ensure_utc(memory.valid_from).isoformat() if memory.valid_from else None,
            "valid_to": ensure_utc(memory.valid_to).isoformat() if memory.valid_to else None,
            "source_id": source.id,
            "source_name": source.source_name,
            "source_type": source.source_type.value,
            "evidence_text": memory.evidence_text,
        })
    db.add_all(revisions.values())


def init_knowledge_history(engine: Engine, *, started_at: datetime | None = None) -> None:
    if engine.dialect.name != "sqlite":
        return

    with Session(engine) as db:
        # Serialize initialization across workers and keep the baseline consistent with writes.
        connection = db.connection()
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        KnowledgeBase.metadata.create_all(connection)
        if db.get(KnowledgeCoverage, 1) is None:
            captured_at = ensure_utc(started_at) or _clock(db)
            db.add(KnowledgeCoverage(id=1, started_at=captured_at))
            _append_revisions(db, set(db.scalars(select(Entity.id))), captured_at)
        db.commit()


def reset_knowledge_history(db: Session) -> None:
    if isinstance(db, ReplaySession) and db.get_bind().dialect.name == "sqlite":
        db.execute(delete(KnowledgeRevision))
        db.get(KnowledgeCoverage, 1).started_at = _clock(db)


def read_knowledge_revision(db: Session, entity: str, known_at: datetime):
    if db.get_bind().dialect.name != "sqlite":
        return None

    revision = (
        select(KnowledgeRevision.captured_at, KnowledgeRevision.claims)
        .where(KnowledgeRevision.entity == entity, KnowledgeRevision.captured_at <= known_at)
        .order_by(KnowledgeRevision.captured_at.desc(), KnowledgeRevision.id.desc())
        .limit(1)
        .subquery()
    )
    # A single read ensures reset cannot mix coverage from one generation with another snapshot.
    return db.execute(
        select(KnowledgeCoverage.started_at, revision.c.captured_at, revision.c.claims)
        .outerjoin(revision, true())
        .where(KnowledgeCoverage.id == 1)
    ).one_or_none()


@event.listens_for(ReplaySession, "before_flush")
def _collect_changed_entities(db, _flush_context, _instances) -> None:
    if db.get_bind().dialect.name != "sqlite":
        return

    changed = db.info.setdefault("knowledge_entities", set())
    for memory in db.new.union(db.dirty).union(db.deleted):
        if isinstance(memory, Memory) and (memory in db.deleted or db.is_modified(memory, include_collections=False)):
            entity_id = memory.entity_id or (memory.entity.id if memory.entity else None)
            if entity_id:
                changed.add(entity_id)
            changed.update(inspect(memory).attrs.entity_id.history.deleted)


@event.listens_for(ReplaySession, "before_commit")
def _record_transaction(db) -> None:
    if db.get_bind().dialect.name != "sqlite" or db.in_nested_transaction():
        return

    db.flush()
    _append_revisions(db, db.info.get("knowledge_entities", set()), _clock(db))


@event.listens_for(ReplaySession, "after_transaction_end")
def _forget_changed_entities(db, transaction) -> None:
    if transaction.parent is None:
        db.info.pop("knowledge_entities", None)
