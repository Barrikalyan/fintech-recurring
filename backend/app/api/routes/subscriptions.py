from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.exceptions import AppException
from app.core.rate_limit import get_client_ip
from app.database import get_db
from app.models.user import User
from app.schemas.subscription import (
    DetectionRequestOptions,
    DetectionResponse,
    ExpenseSummaryResponse,
    MerchantDetailResponse,
    SubscriptionCandidateSchema,
    SubscriptionListResponse,
)
from app.services.audit_service import log_audit
from app.services.subscription_service import (
    resolve_user_merchant_detail,
    run_user_subscription_detection,
)

router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])


@router.post("/detect", response_model=DetectionResponse)
def detect_subscriptions(
    request: Request,
    upload_id: UUID | None = Query(default=None),
    options: DetectionRequestOptions | None = Body(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DetectionResponse:
    """Run recurring payment detection over the authenticated user's transactions."""
    result = run_user_subscription_detection(db, current_user.id, options=options, upload_id=upload_id)

    log_audit(
        db,
        action="SUBSCRIPTION_DETECT",
        user_id=current_user.id,
        entity_type="subscription_detection",
        ip=get_client_ip(request),
        details={
            "total_merchant_groups": result["total_merchant_groups"],
            "recurring_candidates_count": result["recurring_candidates_count"],
            "confirmed_recurring_count": result["confirmed_recurring_count"],
        },
    )
    db.commit()

    return DetectionResponse(
        message="Subscription detection completed.",
        detected_at=result["detected_at"],
        total_merchant_groups=result["total_merchant_groups"],
        recurring_candidates_count=result["recurring_candidates_count"],
        confirmed_recurring_count=result["confirmed_recurring_count"],
        subscriptions=[SubscriptionCandidateSchema(**c) for c in result["subscriptions"]],
        summary=ExpenseSummaryResponse(**result["summary"]),
    )


@router.get("", response_model=SubscriptionListResponse)
def list_subscriptions(
    classification: str | None = Query(default=None),
    frequency: str | None = Query(default=None),
    price_status: str | None = Query(default=None),
    include_non_recurring: bool = Query(default=True),
    min_confidence: float | None = Query(default=None, ge=0.0, le=100.0),
    upload_id: UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SubscriptionListResponse:
    """Return recurring subscription candidates for the authenticated user."""
    result = run_user_subscription_detection(db, current_user.id, upload_id=upload_id)
    candidates = result["subscriptions"]

    filtered = candidates
    if not include_non_recurring:
        filtered = [c for c in filtered if c["is_recurring_candidate"]]
    if classification:
        filtered = [c for c in filtered if c["classification"] == classification]
    if frequency:
        filtered = [c for c in filtered if c["frequency"] == frequency]
    if price_status:
        filtered = [c for c in filtered if c["amount_analysis"]["price_status"] == price_status]
    if min_confidence is not None:
        filtered = [c for c in filtered if c["confidence"]["confidence_score"] >= min_confidence]

    return SubscriptionListResponse(
        detected_at=result["detected_at"],
        total_candidates=len(candidates),
        returned_count=len(filtered),
        subscriptions=[SubscriptionCandidateSchema(**c) for c in filtered],
    )


@router.get("/summary", response_model=ExpenseSummaryResponse)
def get_subscription_summary(
    upload_id: UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExpenseSummaryResponse:
    """Return monthly/annual recurring expense estimates and historical spend summary."""
    result = run_user_subscription_detection(db, current_user.id, upload_id=upload_id)
    return ExpenseSummaryResponse(**result["summary"])


@router.get("/{merchant}", response_model=MerchantDetailResponse)
def get_merchant_subscription_detail(
    merchant: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MerchantDetailResponse:
    """Return detailed cadence, price-change, and confidence breakdown for a merchant."""
    detail = resolve_user_merchant_detail(db, current_user.id, merchant)
    if detail is None:
        raise AppException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No detection analysis found for merchant '{merchant}'.",
            code="SUBSCRIPTION_MERCHANT_NOT_FOUND",
        )
    return MerchantDetailResponse(
        queried_merchant=detail["queried_merchant"],
        resolved_merchant=detail["resolved_merchant"],
        subscription=SubscriptionCandidateSchema(**detail["subscription"]),
        excluded_related_transactions=detail["excluded_related_transactions"],
    )
