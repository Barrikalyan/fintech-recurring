from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.rate_limit import get_client_ip
from app.database import get_db
from app.models.user import User
from app.schemas.optimization import (
    OptimizationAnalyzeRequest,
    OptimizationPreferencesResponse,
    OptimizationPreferencesUpdate,
    OptimizationReportResponse,
    SubscriptionPreferenceRead,
)
from app.services.audit_service import log_audit
from app.services.optimization_agent import run_optimization_agent
from app.services.optimization_engine import (
    get_or_default_preferences,
    upsert_preferences,
)

router = APIRouter(prefix="/optimization", tags=["optimization"])


@router.get("/preferences", response_model=OptimizationPreferencesResponse)
def get_optimization_preferences(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OptimizationPreferencesResponse:
    """Return optional target budget, optimization goal, and per-subscription preferences."""
    settings_row, pref_map = get_or_default_preferences(db, current_user.id)
    return OptimizationPreferencesResponse(
        target_monthly_budget=settings_row.target_monthly_budget if settings_row else None,
        goal=settings_row.goal if settings_row else "balanced",
        subscriptions=[
            SubscriptionPreferenceRead.model_validate(row)
            for row in sorted(pref_map.values(), key=lambda r: r.merchant)
        ],
    )


@router.put("/preferences", response_model=OptimizationPreferencesResponse)
def update_optimization_preferences(
    payload: OptimizationPreferencesUpdate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OptimizationPreferencesResponse:
    """Save optional target monthly budget, optimization goal, and usage/priority overrides."""
    settings_row, all_prefs = upsert_preferences(db, current_user.id, payload)
    log_audit(
        db,
        action="OPTIMIZATION_PREFS_UPDATE",
        user_id=current_user.id,
        entity_type="optimization_settings",
        entity_id=str(settings_row.id),
        ip=get_client_ip(request),
        details={
            "goal": settings_row.goal,
            "has_target_budget": settings_row.target_monthly_budget is not None,
            "preference_count": len(all_prefs),
        },
    )
    db.commit()

    return OptimizationPreferencesResponse(
        target_monthly_budget=settings_row.target_monthly_budget,
        goal=settings_row.goal,
        subscriptions=[SubscriptionPreferenceRead.model_validate(row) for row in all_prefs],
    )


@router.post("/analyze", response_model=OptimizationReportResponse)
def analyze_optimization(
    request: Request,
    payload: OptimizationAnalyzeRequest | None = Body(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OptimizationReportResponse:
    """Run AI Agent 3 (Module 7) over the authenticated user's recurring subscriptions."""
    req = payload or OptimizationAnalyzeRequest()
    report = run_optimization_agent(
        db,
        current_user.id,
        target_monthly_budget_override=req.target_monthly_budget,
        goal_override=req.goal,
        subscription_overrides=req.subscription_overrides,
        use_llm=req.use_llm,
        upload_id=req.upload_id,
    )

    log_audit(
        db,
        action="COST_OPTIMIZATION_SCAN",
        user_id=current_user.id,
        entity_type="optimization_report",
        ip=get_client_ip(request),
        details={
            "analysis_source": report["analysis_source"],
            "overlapping_groups": len(report["overlapping_groups"]),
            "potentially_unused": len(report["potentially_unused"]),
        },
    )
    db.commit()

    return OptimizationReportResponse(**report)


@router.get("", response_model=OptimizationReportResponse)
def get_optimization_report(
    use_llm: bool = Query(default=False),
    upload_id: UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OptimizationReportResponse:
    """Get cost optimization report for the current user (deterministic by default on GET)."""
    report = run_optimization_agent(db, current_user.id, use_llm=use_llm, upload_id=upload_id)
    return OptimizationReportResponse(**report)
