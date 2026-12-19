"""
Routes for alerts, analysis execution, and dashboard summary.
"""

import logging
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from database.db import get_db
from schemas import AlertOut, AnalyzeResponse, SummaryResponse
from services.alert_service import (
    build_dashboard_summary,
    get_stored_alerts,
    run_full_analysis,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Analysis & Alerts"])


@router.post("/analyze", response_model=AnalyzeResponse)
def analyze_transactions(db: Session = Depends(get_db)):
    """
    Analyze all stored transactions for subscription price increases,
    possible duplicate payments, and potential amount anomalies.
    """
    try:
        return run_full_analysis(db)
    except Exception as exc:
        db.rollback()
        logger.exception("Transaction analysis failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Transaction analysis failed. Check the backend logs for details.",
        ) from exc


@router.get("/alerts", response_model=list[AlertOut])
def list_alerts(
    category: Optional[str] = Query(default=None, description="Filter by alert category"),
    severity: Optional[str] = Query(default=None, description="Filter by severity (Low, Medium, High)"),
    merchant: Optional[str] = Query(default=None, description="Filter by exact merchant name"),
    search: Optional[str] = Query(default=None, description="Search merchant, alert ID, or reason"),
    start_date: Optional[str] = Query(default=None, description="Filter start date YYYY-MM-DD"),
    end_date: Optional[str] = Query(default=None, description="Filter end date YYYY-MM-DD"),
    db: Session = Depends(get_db),
):
    """Retrieve detected alerts with optional filtering."""
    return get_stored_alerts(
        db=db,
        category=category,
        severity=severity,
        merchant=merchant,
        search=search,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/summary", response_model=SummaryResponse)
def get_summary(db: Session = Depends(get_db)):
    """Retrieve dashboard metrics and chart datasets from SQLite."""
    return build_dashboard_summary(db)
