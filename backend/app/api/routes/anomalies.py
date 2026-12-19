from typing import Any
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.user import User
from app.services.anomaly_agent import (
    generate_anomalies_csv,
    generate_anomalies_pdf,
    run_anomaly_investigation,
)
from app.services.anomaly_service import run_user_anomaly_detection

router = APIRouter(prefix="/anomalies", tags=["anomalies"])


class InvestigateAlertRequest(BaseModel):
    merchant: str
    category: str
    severity: str = "Low"
    transaction_date: str | None = None
    previous_amount: float | None = None
    current_amount: float | None = None
    percentage_change: float | None = None
    reason: str | None = None
    suggested_action: str | None = None


@router.get("")
def get_anomalies(
    upload_id: UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Run module3 price-increase, Isolation Forest anomaly, and duplicate detection for the current user."""
    return run_user_anomaly_detection(db, current_user.id, upload_id=upload_id)


@router.get("/reports/export")
def export_anomaly_report(
    format: str = Query(default="csv", pattern="^(csv|pdf)$"),
    upload_id: UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Export detected price increases, anomalies, and duplicates as CSV or PDF."""
    data = run_user_anomaly_detection(db, current_user.id, upload_id=upload_id)
    if format == "pdf":
        pdf_bytes = generate_anomalies_pdf(data)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="anomaly_detection_report.pdf"'},
        )
    csv_bytes = generate_anomalies_csv(data)
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="anomaly_detection_report.csv"'},
    )


@router.post("/investigate")
def investigate_anomaly(
    payload: InvestigateAlertRequest = Body(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Run LangGraph + Tavily + Gemini investigation on a flagged alert."""
    return run_anomaly_investigation(db, current_user.id, payload.model_dump())
