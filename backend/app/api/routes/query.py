"""API route for context-aware, temporally accurate, evidence-grounded QA."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.security import enforce_llm_rate_limit
from app.database.session import get_db
from app.schemas.query import QueryRequest, QueryResponse
from app.services.retrieval.qa_synthesizer import GroundedQAService

router = APIRouter(tags=["query"])


def get_qa_service() -> GroundedQAService:
    """FastAPI dependency providing GroundedQAService."""
    return GroundedQAService()


@router.post("/query", response_model=QueryResponse, dependencies=[Depends(enforce_llm_rate_limit)])
def query_memories(
    payload: QueryRequest,
    db: Session = Depends(get_db),
    qa_service: GroundedQAService = Depends(get_qa_service),
) -> QueryResponse:
    """Answer natural-language questions grounded strictly in retrieved memories and provenance."""
    return qa_service.answer_question(db=db, request=payload)

