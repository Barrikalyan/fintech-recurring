from typing import Any
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.user import User
from app.services.orchestrator_agent import (
    generate_multi_agent_insights,
    run_multi_agent_orchestration,
)

router = APIRouter(prefix="/orchestrator", tags=["orchestrator"])


class OrchestratorInvestigateRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=500)
    upload_id: UUID | None = None
    enable_tavily: bool = True


@router.get("/insights")
def get_orchestrator_insights(
    upload_id: UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return cross-agent executive insights across all modules for the current user."""
    return generate_multi_agent_insights(
        db=db,
        user_id=current_user.id,
        upload_id=upload_id,
    )


@router.post("/investigate")
def investigate_query(
    payload: OrchestratorInvestigateRequest = Body(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Run Module 9 Multi-Agent Investigation & Orchestration for the authenticated user."""
    return run_multi_agent_orchestration(
        db=db,
        user_id=current_user.id,
        query=payload.query,
        upload_id=payload.upload_id,
        enable_tavily=payload.enable_tavily,
    )
