"""Read-only lookup of facts as they were known at a specific time."""

from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints
from sqlalchemy.orm import Session

from app.core.enums import MemoryStatus, SourceType, VerificationStatus
from app.database.knowledge_history import read_knowledge_revision
from app.database.session import get_db
from app.services.temporal.validity import ensure_utc, is_valid_at


router = APIRouter(prefix="/knowledge", tags=["knowledge replay"])


class ReplayRequest(BaseModel):
    entity: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    attribute: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    context_key: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)] = "scope:default"
    valid_at: AwareDatetime
    known_at: AwareDatetime


class ReplayClaim(BaseModel):
    memory_id: str
    attribute: str
    context_key: str
    value: str
    normalized_value: str
    status: MemoryStatus
    verification_status: VerificationStatus
    valid_from: AwareDatetime | None
    valid_to: AwareDatetime | None
    source_id: str
    source_name: str
    source_type: SourceType
    evidence_text: str


class ReplayResponse(BaseModel):
    status: Literal["SUPPORTED", "CONFLICTING", "UNCERTAIN", "NOT_FOUND", "HISTORY_UNAVAILABLE"]
    scope: ReplayRequest
    coverage_started_at: AwareDatetime | None = None
    snapshot_at: AwareDatetime | None = None
    claims: list[ReplayClaim] = Field(default_factory=list)


@router.post("/replay", response_model=ReplayResponse)
def replay_knowledge(payload: ReplayRequest, db: Session = Depends(get_db)) -> ReplayResponse:
    known_at = ensure_utc(payload.known_at)
    if known_at > datetime.now(timezone.utc):
        raise HTTPException(status_code=422, detail="Knowledge available at must be in the past or present.")

    version = read_knowledge_revision(db, payload.entity, known_at)
    coverage = ensure_utc(version.started_at) if version else None
    if coverage is None or known_at < coverage:
        return ReplayResponse(status="HISTORY_UNAVAILABLE", scope=payload, coverage_started_at=coverage)

    claims = []
    for item in version.claims or []:
        if item["attribute"] != payload.attribute or item["context_key"] != payload.context_key:
            continue
        claim = ReplayClaim.model_validate(item)
        if (
            claim.status != MemoryStatus.REJECTED
            and claim.verification_status != VerificationStatus.REFUTED
            and is_valid_at(claim.valid_from, claim.valid_to, payload.valid_at)
        ):
            claims.append(claim)

    confirmed = [
        claim for claim in claims
        if claim.status in {MemoryStatus.CURRENT, MemoryStatus.HISTORICAL}
        and claim.verification_status == VerificationStatus.CONFIRMED
    ]
    if not claims:
        status = "NOT_FOUND"
    elif any(claim.status == MemoryStatus.DISPUTED for claim in claims) or len({c.normalized_value for c in confirmed}) > 1:
        status = "CONFLICTING"
    elif confirmed:
        status = "SUPPORTED"
    else:
        status = "UNCERTAIN"

    return ReplayResponse(
        status=status,
        scope=payload,
        coverage_started_at=coverage,
        snapshot_at=ensure_utc(version.captured_at),
        claims=claims,
    )
