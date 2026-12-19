from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_serializer


def _fmt_dec(val: Decimal) -> str:
    return f"{val.quantize(Decimal('0.01'))}"


PredictionStatus = Literal[
    "due_within_7_days",
    "due_within_30_days",
    "due_later",
    "potentially_delayed",
    "insufficient_evidence",
]


class UpcomingPredictionItem(BaseModel):
    merchant: str
    category: str
    frequency: str
    classification: str
    confidence_score: float
    last_payment_date: str | None = None
    predicted_due_date: str | None = None
    days_until: int | None = None
    status: PredictionStatus
    amount_type: Literal["fixed", "estimated", "variable", "unavailable"]
    expected_amount: Decimal
    expected_amount_min: Decimal
    expected_amount_max: Decimal
    monthly_equivalent: Decimal
    interval_consistency_ratio: float
    average_interval_days: float | None = None
    explanation: str
    explanation_source: Literal["gemini_langgraph", "deterministic_fallback"] = "deterministic_fallback"
    uncertainty_reasons: list[str] = Field(default_factory=list)

    @field_serializer(
        "expected_amount",
        "expected_amount_min",
        "expected_amount_max",
        "monthly_equivalent",
    )
    def serialize_money(self, value: Decimal) -> str:
        return _fmt_dec(value)


class UpcomingPredictionsSummary(BaseModel):
    due_7_days_count: int
    due_7_days_total: Decimal
    due_30_days_count: int
    due_30_days_total: Decimal
    potentially_delayed_count: int
    potentially_delayed_total: Decimal = Decimal("0.00")
    total_projected_monthly_outflow: Decimal
    total_projected_annual_outflow: Decimal = Decimal("0.00")

    @field_serializer(
        "due_7_days_total",
        "due_30_days_total",
        "potentially_delayed_total",
        "total_projected_monthly_outflow",
        "total_projected_annual_outflow",
    )
    def serialize_totals(self, value: Decimal) -> str:
        return _fmt_dec(value)


class PredictionGenerateRequest(BaseModel):
    days_ahead: int = Field(default=30, ge=1, le=365)
    include_insufficient: bool = False
    upload_id: str | None = None
    reference_date: str | None = None
    use_llm: bool = True


class UpcomingPredictionsResponse(BaseModel):
    reference_date: str
    timezone: str
    days_ahead: int
    total_tracked: int
    generated_at: str | None = None
    analysis_source: Literal["gemini_langgraph", "deterministic_fallback"] = "deterministic_fallback"
    tools_used: list[str] = Field(default_factory=list)
    model_name: str | None = None
    commitments_summary: str = ""
    summary: UpcomingPredictionsSummary
    predictions: list[UpcomingPredictionItem]
