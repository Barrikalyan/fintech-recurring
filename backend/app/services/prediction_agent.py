"""LangGraph Upcoming Payment Predictor Agent (real @tool + ToolNode + Gemini)."""

from datetime import date, datetime, timezone
import json
import logging
from typing import Annotated, Any, Literal, TypedDict
from uuid import UUID

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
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
    tools_used: list[str]
    model_name: str | None
    commitments_summary: str
    predictions: list[dict[str, Any]]


class _PredictionToolLoopState(TypedDict):
    messages: Annotated[list[Any], add_messages]
    rounds: int


def _make_prediction_tools(forecast: dict[str, Any]) -> list[Any]:
    """Create read-only LangChain @tool wrappers bound strictly to precomputed user forecast."""
    s = forecast["summary"]
    preds = forecast["predictions"]

    @tool
    def get_forecast_summary() -> str:
        """Fetch 7-day, window, monthly, yearly INR commitment totals and reference date."""
        return json.dumps(
            {
                "reference_date": forecast["reference_date"],
                "days_ahead": forecast["days_ahead"],
                "due_7_days_count": s["due_7_days_count"],
                "due_7_days_total_inr": str(s["due_7_days_total"]),
                "due_window_count": s["due_30_days_count"],
                "due_window_total_inr": str(s["due_30_days_total"]),
                "monthly_estimate_inr": str(s["total_projected_monthly_outflow"]),
                "yearly_estimate_inr": str(s["total_projected_annual_outflow"]),
            }
        )

    @tool
    def get_upcoming_renewals() -> str:
        """Fetch upcoming subscription renewals with predicted due dates, amounts, and confidence scores."""
        return json.dumps(
            {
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
                    for p in preds[:25]
                ]
            }
        )

    @tool
    def check_delayed_payments() -> str:
        """Inspect subscriptions flagged as potentially delayed beyond their expected billing date."""
        delayed = [
            {
                "merchant": p["merchant"],
                "predicted_due_date": p["predicted_due_date"],
                "days_until": p["days_until"],
                "expected_amount_inr": str(p["expected_amount"]),
            }
            for p in preds
            if p["status"] == "potentially_delayed"
        ]
        return json.dumps(
            {
                "potentially_delayed_count": s["potentially_delayed_count"],
                "potentially_delayed_total_inr": str(s["potentially_delayed_total"]),
                "items": delayed,
            }
        )

    return [get_forecast_summary, get_upcoming_renewals, check_delayed_payments]


def _run_tool_calling_prediction_narrative(
    llm: Any,
    forecast: dict[str, Any],
    system_prompt: str,
) -> tuple[LLMPredictionNarrative, list[str]]:
    tools = _make_prediction_tools(forecast)
    llm_with_tools = llm.bind_tools(tools)
    tool_node = ToolNode(tools)
    tools_used: list[str] = []

    def _agent_node(loop_state: _PredictionToolLoopState) -> dict[str, Any]:
        response = llm_with_tools.invoke(loop_state["messages"])
        if isinstance(response, AIMessage) and response.tool_calls:
            for tc in response.tool_calls:
                name = tc.get("name")
                if name and name not in tools_used:
                    tools_used.append(name)
        return {"messages": [response], "rounds": loop_state["rounds"] + 1}

    def _should_continue(loop_state: _PredictionToolLoopState) -> str:
        last = loop_state["messages"][-1]
        if (
            isinstance(last, AIMessage)
            and last.tool_calls
            and loop_state["rounds"] < 1
        ):
            return "tools"
        return END

    graph = StateGraph(_PredictionToolLoopState)
    graph.add_node("agent", _agent_node)
    graph.add_node("tools", tool_node)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", _should_continue, {"tools": "tools", END: END})
    graph.add_edge("tools", END)
    compiled = graph.compile()

    result_state = compiled.invoke(
        {
            "messages": [
                SystemMessage(content=system_prompt),
                HumanMessage(
                    content=(
                        "Call ALL relevant tools to retrieve the user's forecast summary, upcoming "
                        "renewals, and any delayed payments."
                    )
                ),
            ],
            "rounds": 0,
        }
    )

    # Collect ToolMessage outputs cleanly (avoids Gemini 3.x missing thought_signature error on replayed AIMessage)
    tool_outputs = {
        getattr(msg, "name", "tool"): getattr(msg, "content", "")
        for msg in result_state["messages"]
        if msg.__class__.__name__ == "ToolMessage"
    }
    if not tool_outputs:
        for t in tools:
            tool_outputs[t.name] = t.invoke({})
            if t.name not in tools_used:
                tools_used.append(t.name)

    structured_llm = llm.with_structured_output(LLMPredictionNarrative)
    synthesis_messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(
            content=(
                "Here are the verified tool outputs executed by LangGraph ToolNode:\n"
                + json.dumps(tool_outputs)
                + "\nNow return the final structured LLMPredictionNarrative JSON using ONLY these exact INR numbers, dates, and merchant names."
            )
        ),
    ]
    narrative: LLMPredictionNarrative = structured_llm.invoke(synthesis_messages)
    return narrative, tools_used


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
            "tools_used": [],
            "model_name": settings.gemini_model if settings.gemini_api_key.strip() else None,
            "commitments_summary": base_summary,
            "predictions": base_predictions,
        }

    system_prompt = (
        "You are the LangGraph Upcoming Payment Predictor AI agent. "
        "Use the provided tools to inspect the user's verified subscription forecast metrics, "
        "then write: "
        "1) A clear commitments_summary mentioning the 7-day due total, window due total, "
        "estimated monthly spend, estimated yearly spend, and any potentially delayed payments. "
        "2) A concise 1-sentence explanation for each merchant including its merchant name, "
        "expected amount in INR, cadence, and renewal timing. "
        "STRICT RULE: Never invent or recalculate amounts; use only the exact INR numbers returned by tools."
    )

    try:
        llm = ChatGoogleGenerativeAI(
            model=settings.gemini_model,
            google_api_key=settings.gemini_api_key,
            temperature=0.2,
            timeout=20,
            max_retries=1,
        )

        tools_used: list[str] = []
        if hasattr(llm, "bind_tools"):
            narrative, tools_used = _run_tool_calling_prediction_narrative(
                llm, forecast, system_prompt
            )
        else:
            # Lightweight fallback path for unit tests supplying a mock without bind_tools
            s = forecast["summary"]
            anonymized_payload = {
                "reference_date": forecast["reference_date"],
                "days_ahead": forecast["days_ahead"],
                "due_7_days_total_inr": str(s["due_7_days_total"]),
                "due_window_total_inr": str(s["due_30_days_total"]),
                "monthly_estimate_inr": str(s["total_projected_monthly_outflow"]),
                "yearly_estimate_inr": str(s["total_projected_annual_outflow"]),
                "subscriptions": [
                    {
                        "merchant": p["merchant"],
                        "expected_amount_inr": str(p["expected_amount"]),
                        "predicted_due_date": p["predicted_due_date"],
                    }
                    for p in base_predictions[:25]
                ],
            }
            structured_llm = llm.with_structured_output(LLMPredictionNarrative)
            narrative = structured_llm.invoke(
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
            "tools_used": tools_used,
            "model_name": settings.gemini_model,
            "commitments_summary": narrative.commitments_summary or base_summary,
            "predictions": updated_preds,
        }
    except Exception as exc:
        _logger.warning("Gemini prediction fallback triggered (%s).", type(exc).__name__)
        return {
            "analysis_source": "deterministic_fallback",
            "tools_used": [],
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
    """Run deterministic calendar-aware forecasting + LangGraph ToolNode Gemini explanation agent."""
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
        "tools_used": final_state.get("tools_used", []),
        "model_name": final_state.get("model_name"),
        "commitments_summary": final_state["commitments_summary"],
        "summary": forecast["summary"],
        "predictions": final_state["predictions"],
    }
