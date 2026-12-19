"""Pydantic schemas for subscription detection, merchant details, and expense summary."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class AmountAnalysisSchema(BaseModel):
    first_amount: float
    previous_amount: Optional[float] = None
    latest_amount: float
    average_amount: float
    min_amount: float
    max_amount: float
    total_historical_amount: float
    std_dev: float
    coefficient_of_variation: float
    absolute_difference: float
    percentage_change: float
    price_status: str
    is_amount_consistent: bool
    has_price_change: bool
    explanation: str


class ConfidenceSchema(BaseModel):
    confidence_score: float = Field(..., ge=0.0, le=100.0)
    classification: str
    score_breakdown: Dict[str, float]
    supporting_evidence: List[str] = Field(default_factory=list)
    uncertainty_reasons: List[str] = Field(default_factory=list)
    scoring_method: str
    scoring_disclaimer: str


class CandidateTransactionSchema(BaseModel):
    row_number: Optional[int] = None
    transaction_date: str
    description: str
    amount: float
    transaction_reference: Optional[str] = None
    currency: str = "INR"
    merchant_confidence: Optional[float] = None
    merchant_match_method: Optional[str] = None


class SubscriptionCandidateSchema(BaseModel):
    merchant: str
    category: str
    currency: str = "INR"
    is_known_merchant: bool
    merchant_confidence: float
    merchant_match_method: str
    original_descriptions: List[str]
    transaction_count: int
    payment_dates: List[str]
    intervals_days: List[int]
    average_interval_days: Optional[float] = None
    interval_std_days: float
    history_span_days: int
    interval_consistency_ratio: float
    matched_intervals: int
    total_intervals: int
    frequency: str
    next_expected_date: Optional[str] = None
    classification: str
    is_recurring_candidate: bool
    is_confirmed_recurring: bool
    estimated_monthly_equivalent: float
    estimated_annual_equivalent: float
    amount_analysis: AmountAnalysisSchema
    confidence: ConfidenceSchema
    explanation: str
    transactions: List[CandidateTransactionSchema]


class DetectionRequestOptions(BaseModel):
    similarity_threshold: Optional[float] = Field(
        default=None,
        ge=50.0,
        le=100.0,
        description="Optional override for RapidFuzz unknown merchant clustering threshold (50-100).",
    )
    alias_threshold: Optional[float] = Field(
        default=None,
        ge=50.0,
        le=100.0,
        description="Optional override for RapidFuzz known alias threshold (50-100).",
    )
    min_interval_consistency_ratio: Optional[float] = Field(
        default=None,
        ge=0.5,
        le=1.0,
        description="Optional override for minimum fraction of intervals matching a cadence.",
    )


class ExpenseSummaryResponse(BaseModel):
    currency: str
    counts: Dict[str, int]
    estimates: Dict[str, Any]
    actual_historical_expenditure: Dict[str, Any]
    merchant_wise_expenditure: List[Dict[str, Any]]
    monthly_subscription_breakdown: List[Dict[str, Any]]
    potential_cost_changes: List[Dict[str, Any]]
    assumptions: List[str]


class DetectionResponse(BaseModel):
    message: str
    detected_at: str
    total_merchant_groups: int
    recurring_candidates_count: int
    confirmed_recurring_count: int
    subscriptions: List[SubscriptionCandidateSchema]
    summary: ExpenseSummaryResponse


class SubscriptionListResponse(BaseModel):
    detected_at: Optional[str] = None
    total_candidates: int
    returned_count: int
    subscriptions: List[SubscriptionCandidateSchema]


class MerchantDetailResponse(BaseModel):
    queried_merchant: str
    resolved_merchant: str
    subscription: SubscriptionCandidateSchema
    excluded_related_transactions: List[Dict[str, Any]] = Field(default_factory=list)
