from datetime import date
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.user import User
from app.schemas.prediction import PredictionGenerateRequest, UpcomingPredictionsResponse
from app.services.prediction_agent import run_prediction_agent

router = APIRouter(prefix="/predictions", tags=["predictions"])


@router.get("/upcoming", response_model=UpcomingPredictionsResponse)
def get_upcoming_predictions(
    days_ahead: int = Query(default=30, ge=1, le=365),
    include_insufficient: bool = Query(default=False),
    upload_id: UUID | None = Query(default=None),
    reference_date: date | None = Query(default=None),
    use_llm: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UpcomingPredictionsResponse:
    """Return upcoming subscription renewal predictions (deterministic by default on GET)."""
    result = run_prediction_agent(
        db,
        current_user.id,
        days_ahead=days_ahead,
        include_insufficient=include_insufficient,
        upload_id=upload_id,
        reference_date=reference_date,
        use_llm=use_llm,
    )
    return UpcomingPredictionsResponse(**result)


@router.post("/generate", response_model=UpcomingPredictionsResponse)
def generate_predictions(
    payload: PredictionGenerateRequest | None = Body(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UpcomingPredictionsResponse:
    """Run the LangGraph + Gemini Upcoming Payment Predictor agent for the current user."""
    req = payload or PredictionGenerateRequest()
    parsed_upload_id = UUID(req.upload_id) if req.upload_id else None
    parsed_ref_date = date.fromisoformat(req.reference_date[:10]) if req.reference_date else None
    result = run_prediction_agent(
        db,
        current_user.id,
        days_ahead=req.days_ahead,
        include_insufficient=req.include_insufficient,
        upload_id=parsed_upload_id,
        reference_date=parsed_ref_date,
        use_llm=req.use_llm,
    )
    return UpcomingPredictionsResponse(**result)
