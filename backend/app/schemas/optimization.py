from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_serializer


def _fmt_dec(val: Decimal) -> str:
    return f"{val.quantize(Decimal('0.01'))}"


UsageLevel = Literal["frequent", "occasional", "rarely", "unused", "unknown"]
PriorityLevel = Literal["essential", "nice_to_have", "low_priority"]
OptimizationGoal = Literal["balanced", "aggressive", "conservative"]


class SubscriptionPreferenceInput(BaseModel):
    merchant: str = Field(min_length=1, max_length=255)
    usage_level: UsageLevel = "unknown"
    priority: PriorityLevel | None = None
    keep: bool = False


class SubscriptionPreferenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    merchant: str
    usage_level: str
    priority: str | None = None
    keep: bool
    updated_at: datetime | None = None


class OptimizationPreferencesUpdate(BaseModel):
    target_monthly_budget: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    goal: OptimizationGoal = "balanced"
    subscriptions: list[SubscriptionPreferenceInput] = Field(default_factory=list)


class OptimizationPreferencesResponse(BaseModel):
    target_monthly_budget: Decimal | None = None
    goal: OptimizationGoal = "balanced"
    subscriptions: list[SubscriptionPreferenceRead] = Field(default_factory=list)

    @field_serializer("target_monthly_budget")
    def serialize_budget(self, value: Decimal | None) -> str | None:
        return _fmt_dec(value) if value is not None else None


class OptimizationAnalyzeRequest(BaseModel):
    target_monthly_budget: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    goal: OptimizationGoal | None = None
    subscription_overrides: list[SubscriptionPreferenceInput] = Field(default_factory=list)
    use_llm: bool = True
    upload_id: UUID | None = None


class OverlapSubscriptionItem(BaseModel):
    merchant: str
    category: str
    frequency: str
    monthly_cost: Decimal
    annual_cost: Decimal
    usage_level: str
    priority: str | None = None
    keep: bool

    @field_serializer("monthly_cost", "annual_cost")
    def serialize_costs(self, value: Decimal) -> str:
        return _fmt_dec(value)


class OverlapGroupSchema(BaseModel):
    overlap_type: Literal["same_category", "cross_bundle"]
    category: str
    subscriptions: list[OverlapSubscriptionItem]
    total_monthly_cost: Decimal
    recommended_keep_merchant: str | None = None
    estimated_monthly_savings: Decimal
    estimated_annual_savings: Decimal
    explanation: str

    @field_serializer("total_monthly_cost", "estimated_monthly_savings", "estimated_annual_savings")
    def serialize_amounts(self, value: Decimal) -> str:
        return _fmt_dec(value)


class UnusedCandidateSchema(BaseModel):
    merchant: str
    category: str
    frequency: str
    monthly_cost: Decimal
    annual_cost: Decimal
    usage_status: Literal["unused_confirmed", "underutilized", "potentially_unused"]
    usage_level: str
    priority: str | None = None
    reason: str

    @field_serializer("monthly_cost", "annual_cost")
    def serialize_amounts(self, value: Decimal) -> str:
        return _fmt_dec(value)


class OptimizationRecommendationSchema(BaseModel):
    merchant: str
    action_type: Literal["consolidate_overlap", "cancel_unused", "review_potentially_unused", "downgrade_or_pause", "keep_essential"]
    title: str
    reason: str
    confidence_note: Literal["user_confirmed_usage", "overlap_signal", "potentially_unused_no_usage_data"]
    estimated_monthly_savings: Decimal
    estimated_annual_savings: Decimal

    @field_serializer("estimated_monthly_savings", "estimated_annual_savings")
    def serialize_savings(self, value: Decimal) -> str:
        return _fmt_dec(value)


class OptimizationReportResponse(BaseModel):
    analyzed_at: str
    analysis_source: Literal["gemini_langgraph", "deterministic_fallback"]
    tools_used: list[str] = Field(default_factory=list)
    total_recurring_subscriptions: int
    current_monthly_recurring_spend: Decimal
    current_annual_recurring_spend: Decimal
    target_monthly_budget: Decimal | None = None
    budget_gap_monthly: Decimal | None = None
    goal: str
    estimated_monthly_savings: Decimal
    estimated_annual_savings: Decimal
    overlapping_groups: list[OverlapGroupSchema]
    potentially_unused: list[UnusedCandidateSchema]
    recommendations: list[OptimizationRecommendationSchema]
    summary_headline: str
    budget_advice: str | None = None
    disclaimer: str

    @field_serializer(
        "current_monthly_recurring_spend",
        "current_annual_recurring_spend",
        "target_monthly_budget",
        "budget_gap_monthly",
        "estimated_monthly_savings",
        "estimated_annual_savings",
    )
    def serialize_money(self, value: Decimal | None) -> str | None:
        return _fmt_dec(value) if value is not None else None
