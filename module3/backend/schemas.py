"""
Pydantic v2 request and response schemas for consistent, predictable API contracts.
"""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class TransactionOut(BaseModel):
    id: int
    transaction_id: str
    merchant: str
    raw_merchant: str
    amount: float
    currency: str
    date: str
    category: Optional[str] = None
    payment_method: Optional[str] = None
    description: Optional[str] = None
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class RowError(BaseModel):
    row_number: int
    transaction_id: Optional[str] = None
    error: str


class UploadResponse(BaseModel):
    batch_id: str
    filename: str
    total_rows: int
    imported_count: int
    rejected_count: int
    skipped_existing_count: int
    errors: List[RowError] = Field(default_factory=list)
    message: str


class AlertOut(BaseModel):
    alert_id: str
    run_id: str
    merchant: str
    category: str
    previous_amount: Optional[float] = None
    current_amount: float
    increase_amount: Optional[float] = None
    percentage_change: Optional[float] = None
    transaction_date: str
    severity: str
    reason: str
    suggested_action: str
    related_transaction_ids: List[str] = Field(default_factory=list)
    anomaly_score: Optional[float] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: Optional[datetime] = None


class AnalyzeResponse(BaseModel):
    run_id: str
    total_transactions_analyzed: int
    total_alerts_detected: int
    price_increases_detected: int
    possible_duplicates_detected: int
    anomalies_detected: int
    alerts: List[AlertOut]
    message: str


class SummaryCounts(BaseModel):
    total_transactions_analyzed: int
    total_stored_transactions: int
    total_alerts_detected: int
    price_increases_detected: int
    possible_duplicates_detected: int
    anomalies_detected: int
    total_spend: float
    currency: str
    last_analyzed_at: Optional[datetime] = None


class SubscriptionHistoryPoint(BaseModel):
    date: str
    merchant: str
    amount: float


class MonthlyTrendPoint(BaseModel):
    month: str
    total_amount: float
    transaction_count: int


class AlertDistributionPoint(BaseModel):
    category: str
    count: int


class MerchantSpendingPoint(BaseModel):
    merchant: str
    total_amount: float
    transaction_count: int
    average_amount: float


class SummaryResponse(BaseModel):
    summary: SummaryCounts
    subscription_history: List[Dict[str, Any]]
    subscription_merchants: List[str]
    monthly_trends: List[MonthlyTrendPoint]
    alert_distribution: List[AlertDistributionPoint]
    merchant_spending: List[MerchantSpendingPoint]
    severity_thresholds: Dict[str, Any]


class InvestigateRequest(BaseModel):
    detection_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    detection_type: Literal["anomaly", "duplicate", "price_increase"]


class InvestigationOut(BaseModel):
    investigation_id: str
    detection_type: Literal["anomaly", "duplicate", "price_increase"]
    merchant: str
    investigation_status: Literal["completed", "insufficient_evidence"]
    original_detection: Dict[str, Any]
    evidence: List[Dict[str, Any]]
    subscription_findings: Dict[str, Any]
    historical_comparison: Dict[str, Any]
    mandate_findings: Dict[str, Any]
    related_alerts: List[Dict[str, Any]]
    external_research: List[Dict[str, Any]]
    investigation_summary: str
    possible_explanation: str
    confidence: Optional[float] = None
    evidence_completeness: float
    missing_information: List[str]
    recommended_actions: List[str]
    sources: List[Dict[str, Any]]
    explanation_mode: Literal["gemini", "evidence_only"]
    created_at: datetime

    model_config = {"from_attributes": True}
