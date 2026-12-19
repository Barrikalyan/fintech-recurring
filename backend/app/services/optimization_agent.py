"""LangGraph AI Agent 3 for Subscription Usage & Cost Optimization (Gemini + deterministic fallback)."""

from datetime import datetime, timezone
from decimal import Decimal
import json
import logging
from typing import Any, Literal, TypedDict
from uuid import UUID

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.schemas.optimization import SubscriptionPreferenceInput
from app.services.optimization_engine import analyze_cost_optimization

_logger = logging.getLogger(__name__)

_DISCLAIMER = (
    "Without direct app usage telemetry, unverified subscriptions are flagged only as "
    "potentially unused so you can confirm whether they are still needed."
)


class LLMRecommendationItem(BaseModel):
    merchant: str
    title: str
    reason: str


class LLMAgentNarrative(BaseModel):
    summary_headline: str
    budget_advice: str | None = None
    recommendations: list[LLMRecommendationItem] = Field(default_factory=list)


class AgentState(TypedDict, total=False):
    metrics: dict[str, Any]
    use_llm: bool
    analysis_source: Literal["gemini_langgraph", "deterministic_fallback"]
    summary_headline: str
    budget_advice: str | None
    recommendations: list[dict[str, Any]]


def _build_deterministic_recommendations(metrics: dict[str, Any]) -> tuple[str, str | None, list[dict[str, Any]]]:
    recs: list[dict[str, Any]] = []
    seen_merchants: set[str] = set()
    overlap_map: dict[str, Decimal] = metrics.get("overlap_savings_by_merchant", {})

    for item in metrics["potentially_unused"]:
        m_key = item["merchant"].upper()
        seen_merchants.add(m_key)
        status = item["usage_status"]
        if status == "unused_confirmed":
            action_type = "cancel_unused"
            title = f"Cancel unused {item['merchant']} subscription"
            conf_note = "user_confirmed_usage"
        elif status == "underutilized":
            action_type = "downgrade_or_pause"
            title = f"Pause or downgrade rarely used {item['merchant']}"
            conf_note = "user_confirmed_usage"
        else:
            action_type = (
                "consolidate_overlap" if m_key in overlap_map else "review_potentially_unused"
            )
            title = (
                f"Review overlapping {item['merchant']} ({item['category']})"
                if m_key in overlap_map
                else f"Review potentially unused {item['merchant']}"
            )
            conf_note = (
                "overlap_signal" if m_key in overlap_map else "potentially_unused_no_usage_data"
            )

        recs.append(
            {
                "merchant": item["merchant"],
                "action_type": action_type,
                "title": title,
                "reason": item["reason"],
                "confidence_note": conf_note,
                "estimated_monthly_savings": item["monthly_cost"],
                "estimated_annual_savings": item["annual_cost"],
            }
        )

    for group in metrics["overlapping_groups"]:
        keep_m = group.get("recommended_keep_merchant")
        for sub in group["subscriptions"]:
            m_key = sub["merchant"].upper()
            if m_key in seen_merchants or sub["keep"] or sub["priority"] == "essential":
                continue
            if keep_m and sub["merchant"] == keep_m:
                continue
            seen_merchants.add(m_key)
            recs.append(
                {
                    "merchant": sub["merchant"],
                    "action_type": "consolidate_overlap",
                    "title": f"Consolidate {group['category']} overlap ({sub['merchant']})",
                    "reason": group["explanation"],
                    "confidence_note": "overlap_signal",
                    "estimated_monthly_savings": sub["monthly_cost"],
                    "estimated_annual_savings": sub["annual_cost"],
                }
            )

    total_subs = metrics["total_recurring_subscriptions"]
    est_m = metrics["estimated_monthly_savings"]
    est_a = metrics["estimated_annual_savings"]

    if total_subs == 0:
        headline = "No recurring subscriptions detected yet. Upload a statement to run cost optimization."
    elif est_m > Decimal("0.00"):
        headline = (
            f"Found ₹{est_m:.2f}/month (₹{est_a:.2f}/year) in potential savings across "
            f"{len(metrics['overlapping_groups'])} overlap(s) and {len(metrics['potentially_unused'])} review candidate(s)."
        )
    else:
        headline = f"Your {total_subs} recurring subscriptions show no obvious overlaps or unused waste."

    budget_advice: str | None = None
    target = metrics.get("target_monthly_budget")
    gap = metrics.get("budget_gap_monthly")
    if target is not None:
        if gap is not None and gap > Decimal("0.00"):
            budget_advice = (
                f"Your recurring spend (₹{metrics['current_monthly_recurring_spend']:.2f}/mo) is "
                f"₹{gap:.2f}/mo above your ₹{target:.2f}/mo target. Reviewing the top recommendations "
                f"above could recover up to ₹{est_m:.2f}/mo."
            )
        else:
            budget_advice = (
                f"Your recurring spend (₹{metrics['current_monthly_recurring_spend']:.2f}/mo) is "
                f"within your ₹{target:.2f}/mo target budget."
            )

    return headline, budget_advice, recs


def _reason_node(state: AgentState) -> AgentState:
    metrics = state["metrics"]
    headline, budget_advice, base_recs = _build_deterministic_recommendations(metrics)

    if (
        not state.get("use_llm", True)
        or not settings.gemini_api_key.strip()
        or metrics["total_recurring_subscriptions"] == 0
    ):
        return {
            "analysis_source": "deterministic_fallback",
            "summary_headline": headline,
            "budget_advice": budget_advice,
            "recommendations": base_recs,
        }

    # Privacy-safe anonymized summary (no user_id, email, reference_id, or raw bank descriptions)
    anonymized_context = {
        "goal": metrics["goal"],
        "current_monthly_spend_inr": str(metrics["current_monthly_recurring_spend"]),
        "target_monthly_budget_inr": (
            str(metrics["target_monthly_budget"])
            if metrics["target_monthly_budget"] is not None
            else None
        ),
        "budget_gap_inr": (
            str(metrics["budget_gap_monthly"])
            if metrics["budget_gap_monthly"] is not None
            else None
        ),
        "estimated_monthly_savings_inr": str(metrics["estimated_monthly_savings"]),
        "overlapping_groups": [
            {
                "category": g["category"],
                "recommended_keep": g["recommended_keep_merchant"],
                "items": [
                    {
                        "merchant": s["merchant"],
                        "monthly_cost_inr": str(s["monthly_cost"]),
                        "usage_level": s["usage_level"],
                        "priority": s["priority"],
                        "keep": s["keep"],
                    }
                    for s in g["subscriptions"]
                ],
            }
            for g in metrics["overlapping_groups"]
        ],
        "candidates": [
            {
                "merchant": r["merchant"],
                "action_type": r["action_type"],
                "confidence_note": r["confidence_note"],
                "monthly_savings_inr": str(r["estimated_monthly_savings"]),
                "baseline_reason": r["reason"],
            }
            for r in base_recs
        ],
    }

    try:
        llm = ChatGoogleGenerativeAI(
            model=settings.gemini_model,
            google_api_key=settings.gemini_api_key,
            temperature=0.2,
            timeout=15,
            max_retries=1,
        )
        structured_llm = llm.with_structured_output(LLMAgentNarrative)
        system_prompt = (
            "You are AI Agent 3, a prudent personal-finance subscription cost optimization advisor. "
            "Given verified JSON facts about a user's recurring subscriptions, overlaps, and optional preferences, "
            "write concise, actionable recommendations. "
            "STRICT RULES: "
            "1) Never invent or recalculate numbers—use only the INR amounts provided. "
            "2) Whenever confidence_note is 'potentially_unused_no_usage_data', state clearly that usage is unverified / potentially unused (never call it definitively unused). "
            "3) For overlaps, suggest reviewing whether both services are needed rather than commanding cancellation. "
            "4) Always include the exact merchant name in every recommendation title and reason (e.g., 'Cancel unused CULT.FIT')."
        )
        narrative: LLMAgentNarrative = structured_llm.invoke(
            [
                SystemMessage(content=system_prompt),
                HumanMessage(content=json.dumps(anonymized_context)),
            ]
        )

        llm_by_merchant = {
            item.merchant.strip().upper(): item for item in narrative.recommendations
        }
        enriched_recs = []
        for rec in base_recs:
            llm_item = llm_by_merchant.get(rec["merchant"].upper())
            updated = dict(rec)
            if llm_item:
                updated["title"] = llm_item.title[:140]
                updated["reason"] = llm_item.reason[:400]
            enriched_recs.append(updated)

        return {
            "analysis_source": "gemini_langgraph",
            "summary_headline": narrative.summary_headline or headline,
            "budget_advice": narrative.budget_advice if metrics["target_monthly_budget"] is not None else None,
            "recommendations": enriched_recs,
        }
    except Exception as exc:
        _logger.warning("Gemini optimization fallback triggered (%s).", type(exc).__name__)
        return {
            "analysis_source": "deterministic_fallback",
            "summary_headline": headline,
            "budget_advice": budget_advice,
            "recommendations": base_recs,
        }


def _build_optimization_graph():
    builder = StateGraph(AgentState)
    builder.add_node("reason_and_recommend", _reason_node)
    builder.add_edge(START, "reason_and_recommend")
    builder.add_edge("reason_and_recommend", END)
    return builder.compile()


_OPTIMIZATION_GRAPH = _build_optimization_graph()


def run_optimization_agent(
    db: Session,
    user_id: UUID,
    *,
    target_monthly_budget_override: Decimal | None = None,
    goal_override: str | None = None,
    subscription_overrides: list[SubscriptionPreferenceInput] | None = None,
    use_llm: bool = True,
    upload_id: UUID | None = None,
) -> dict[str, Any]:
    """Execute deterministic savings engine + LangGraph Gemini optimization agent."""
    metrics = analyze_cost_optimization(
        db,
        user_id,
        target_monthly_budget_override=target_monthly_budget_override,
        goal_override=goal_override,
        subscription_overrides=subscription_overrides,
        upload_id=upload_id,
    )

    final_state: AgentState = _OPTIMIZATION_GRAPH.invoke(
        {
            "metrics": metrics,
            "use_llm": use_llm,
        }
    )

    return {
        "analyzed_at": datetime.now(timezone.utc).isoformat(),
        "analysis_source": final_state["analysis_source"],
        "total_recurring_subscriptions": metrics["total_recurring_subscriptions"],
        "current_monthly_recurring_spend": metrics["current_monthly_recurring_spend"],
        "current_annual_recurring_spend": metrics["current_annual_recurring_spend"],
        "target_monthly_budget": metrics["target_monthly_budget"],
        "budget_gap_monthly": metrics["budget_gap_monthly"],
        "goal": metrics["goal"],
        "estimated_monthly_savings": metrics["estimated_monthly_savings"],
        "estimated_annual_savings": metrics["estimated_annual_savings"],
        "overlapping_groups": metrics["overlapping_groups"],
        "potentially_unused": metrics["potentially_unused"],
        "recommendations": final_state["recommendations"],
        "summary_headline": final_state["summary_headline"],
        "budget_advice": final_state["budget_advice"],
        "disclaimer": _DISCLAIMER,
    }
