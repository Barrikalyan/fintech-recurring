"""LangGraph Upcoming Payment Predictor Agent (Gemini + deterministic fallback)."""

from datetime import date, datetime, timezone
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
from app.services.prediction_service import get_user_upcoming_predictions

_logger = logging.getLogger(__name__)


class LLMPredictionItemExplanation(BaseModel):
    merchant: str
    explanation: str


class LLMPredictionNarrative(BaseModel):
    commitments_summary: str
    merchant_explanations: list[LLMPredictionItemExplanation] = Field(default_factory=list)


class PredictionAgentState(TypedDict, total=False):
    forecast: dict[str, Any]
    use_llm: bool
    analysis_source: Literal["gemini_langgraph", "deterministic_fallback"]
    model_name: str | None
    commitments_summary: str
    predictions: list[dict[str, Any]]


def _forecast_reason_node(state: PredictionAgentState) -> PredictionAgentState:
    forecast = state["forecast"]
    base_predictions = forecast["predictions"]
    base_summary = forecast["commitments_summary"]

    if (
        not state.get("use_llm", True)
        or not settings.gemini_api_key.strip()
        or not base_predictions
    ):
        return {
            "analysis_source": "deterministic_fallback",
            "model_name": settings.gemini_model if settings.gemini_api_key.strip() else None,
            "commitments_summary": base_summary,
            "predictions": base_predictions,
        }

    # Privacy-safe anonymized summary (no user_id, email, reference_id, or raw bank descriptions)
    s = forecast["summary"]
    anonymized_payload = {
        "reference_date": forecast["reference_date"],
        "days_ahead": forecast["days_ahead"],
        "due_7_days_count": s["due_7_days_count"],
        "due_7_days_total_inr": str(s["due_7_days_total"]),
        "due_window_count": s["due_30_days_count"],
        "due_window_total_inr": str(s["due_30_days_total"]),
        "monthly_estimate_inr": str(s["total_projected_monthly_outflow"]),
        "yearly_estimate_inr": str(s["total_projected_annual_outflow"]),
        "potentially_delayed_count": s["potentially_delayed_count"],
        "potentially_delayed_total_inr": str(s["potentially_delayed_total"]),
        "subscriptions": [
            {
                "merchant": p["merchant"],
                "category": p["category"],
                "frequency": p["frequency"],
                "predicted_due_date": p["predicted_due_date"],
                "days_until": p["days_until"],
                "status": p["status"],
                "expected_amount_inr": str(p["expected_amount"]),
                "amount_type": p["amount_type"],
                "confidence_score": p["confidence_score"],
            }
            for p in base_predictions[:25]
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
        structured_llm = llm.with_structured_output(LLMPredictionNarrative)
        system_prompt = (
            "You are the LangGraph Upcoming Payment Predictor AI agent. "
            "Given verified JSON forecast metrics for a user's recurring subscriptions, "
            "write: "
            "1) A clear commitments_summary mentioning the 7-day due total, window due total, "
            "estimated monthly spend, estimated yearly spend, and any potentially delayed payments. "
            "2) A concise 1-sentence explanation for each merchant including its merchant name, "
            "expected amount in INR, cadence, and renewal timing. "
            "STRICT RULE: Never invent or recalculate amounts; use only the exact INR numbers provided."
        )
        narrative: LLMPredictionNarrative = structured_llm.invoke(
            [
                SystemMessage(content=system_prompt),
                HumanMessage(content=json.dumps(anonymized_payload)),
            ]
        )

        by_merchant = {
            item.merchant.strip().upper(): item.explanation
            for item in narrative.merchant_explanations
        }
        updated_preds: list[dict[str, Any]] = []
        for pred in base_predictions:
            copy_p = dict(pred)
            ai_exp = by_merchant.get(pred["merchant"].strip().upper())
            if ai_exp:
                copy_p["explanation"] = ai_exp[:350]
                copy_p["explanation_source"] = "gemini_langgraph"
            updated_preds.append(copy_p)

        return {
            "analysis_source": "gemini_langgraph",
            "model_name": settings.gemini_model,
            "commitments_summary": narrative.commitments_summary or base_summary,
            "predictions": updated_preds,
        }
    except Exception as exc:
        _logger.warning("Gemini prediction fallback triggered (%s).", type(exc).__name__)
        return {
            "analysis_source": "deterministic_fallback",
            "model_name": settings.gemini_model,
            "commitments_summary": base_summary,
            "predictions": base_predictions,
        }


def _build_prediction_graph():
    builder = StateGraph(PredictionAgentState)
    builder.add_node("forecast_and_explain", _forecast_reason_node)
    builder.add_edge(START, "forecast_and_explain")
    builder.add_edge("forecast_and_explain", END)
    return builder.compile()


_PREDICTION_GRAPH = _build_prediction_graph()


def run_prediction_agent(
    db: Session,
    user_id: UUID,
    *,
    days_ahead: int = 30,
    include_insufficient: bool = False,
    upload_id: UUID | None = None,
    reference_date: date | None = None,
    use_llm: bool = True,
) -> dict[str, Any]:
    """Run deterministic calendar-aware forecasting + LangGraph Gemini explanation agent."""
    forecast = get_user_upcoming_predictions(
        db,
        user_id,
        days_ahead=days_ahead,
        include_insufficient=include_insufficient,
        upload_id=upload_id,
        reference_date=reference_date,
    )

    final_state: PredictionAgentState = _PREDICTION_GRAPH.invoke(
        {
            "forecast": forecast,
            "use_llm": use_llm,
        }
    )

    return {
        "reference_date": forecast["reference_date"],
        "timezone": forecast["timezone"],
        "days_ahead": forecast["days_ahead"],
        "total_tracked": forecast["total_tracked"],
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "analysis_source": final_state["analysis_source"],
        "model_name": final_state.get("model_name"),
        "commitments_summary": final_state["commitments_summary"],
        "summary": forecast["summary"],
        "predictions": final_state["predictions"],
    }
