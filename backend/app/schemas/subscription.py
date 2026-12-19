from typing import Any

from pydantic import BaseModel, Field


class AmountAnalysisSchema(BaseModel):
    first_amount: float
    previous_amount: float | None = None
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
    score_breakdown: dict[str, float]
    supporting_evidence: list[str] = Field(default_factory=list)
    uncertainty_reasons: list[str] = Field(default_factory=list)
    scoring_method: str
    scoring_disclaimer: str


class CandidateTransactionSchema(BaseModel):
    row_number: int | None = None
    transaction_date: str
    description: str
    amount: float
    transaction_reference: str | None = None
    currency: str = "INR"
    merchant_confidence: float | None = None
    merchant_match_method: str | None = None


class SubscriptionCandidateSchema(BaseModel):
    merchant: str
    category: str
    currency: str = "INR"
    is_known_merchant: bool
    merchant_confidence: float
    merchant_match_method: str
    original_descriptions: list[str]
    transaction_count: int
    payment_dates: list[str]
    intervals_days: list[int]
    average_interval_days: float | None = None
    interval_std_days: float
    history_span_days: int
    interval_consistency_ratio: float
    matched_intervals: int
    total_intervals: int
    frequency: str
    next_expected_date: str | None = None
    classification: str
    is_recurring_candidate: bool
    is_confirmed_recurring: bool
    estimated_monthly_equivalent: float
    estimated_annual_equivalent: float
    amount_analysis: AmountAnalysisSchema
    confidence: ConfidenceSchema
    explanation: str
    transactions: list[CandidateTransactionSchema]


class DetectionRequestOptions(BaseModel):
    similarity_threshold: float | None = Field(default=None, ge=50.0, le=100.0)
    alias_threshold: float | None = Field(default=None, ge=50.0, le=100.0)
    min_interval_consistency_ratio: float | None = Field(default=None, ge=0.5, le=1.0)


class ExpenseSummaryResponse(BaseModel):
    currency: str
    counts: dict[str, int]
    estimates: dict[str, Any]
    actual_historical_expenditure: dict[str, Any]
    merchant_wise_expenditure: list[dict[str, Any]]
    monthly_subscription_breakdown: list[dict[str, Any]]
    potential_cost_changes: list[dict[str, Any]]
    assumptions: list[str]


class DetectionResponse(BaseModel):
    message: str
    detected_at: str
    total_merchant_groups: int
    recurring_candidates_count: int
    confirmed_recurring_count: int
    subscriptions: list[SubscriptionCandidateSchema]
    summary: ExpenseSummaryResponse


class SubscriptionListResponse(BaseModel):
    detected_at: str | None = None
    total_candidates: int
    returned_count: int
    subscriptions: list[SubscriptionCandidateSchema]


class MerchantDetailResponse(BaseModel):
    queried_merchant: str
    resolved_merchant: str
    subscription: SubscriptionCandidateSchema
    excluded_related_transactions: list[dict[str, Any]] = Field(default_factory=list)
