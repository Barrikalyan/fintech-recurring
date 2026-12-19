"""LangGraph Anomaly & Price-Increase Investigation Agent (Tavily + historical evidence + Gemini)."""

import csv
from decimal import Decimal
import io
import json
import logging
import re
from statistics import median
from typing import Annotated, Any, Literal, TypedDict
from uuid import UUID

from fpdf import FPDF
import httpx
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.services.anomaly_service import run_user_anomaly_detection
from app.services.transaction_service import get_user_transactions

_logger = logging.getLogger(__name__)

_SAFE_PUBLIC_PROVIDERS = {
    "netflix": "Netflix India",
    "spotify": "Spotify India",
    "amazon prime": "Amazon Prime India",
    "prime video": "Amazon Prime Video India",
    "disney+ hotstar": "Disney+ Hotstar India",
    "hotstar": "Disney+ Hotstar India",
    "youtube premium": "YouTube Premium India",
    "google one": "Google One India",
    "icloud": "Apple iCloud India",
    "apple icloud": "Apple iCloud India",
    "microsoft 365": "Microsoft 365 India",
    "adobe": "Adobe Creative Cloud India",
    "jio": "Jio India",
    "airtel": "Airtel India",
    "cult.fit": "Cult.fit India",
    "dropbox": "Dropbox",
}


def _csv_safe(val: Any) -> str:
    text = str(val if val is not None else "")
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


def _pdf_safe(text: Any) -> str:
    val = str(text if text is not None else "").replace("₹", "INR ")
    val = val.replace("\u2013", "-").replace("\u2014", "-")
    val = val.replace("\u2018", "'").replace("\u2019", "'")
    val = val.replace("\u201c", '"').replace("\u201d", '"')
    val = val.encode("latin-1", errors="replace").decode("latin-1")
    return " ".join(c if c.isprintable() else " " for c in val).strip()


def generate_anomalies_csv(data: dict[str, Any]) -> bytes:
    """Export detected price increases, anomalies, and possible duplicates as formula-safe CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Category",
            "Severity",
            "Merchant",
            "Transaction Date",
            "Previous Amount (INR)",
            "Current Amount (INR)",
            "Percentage Change (%)",
            "Anomaly Score",
            "Reason",
            "Suggested Action",
        ]
    )
    alerts = (
        list(data.get("price_increases") or [])
        + list(data.get("anomalies") or [])
        + list(data.get("duplicate_payments") or [])
    )
    for item in alerts:
        writer.writerow(
            [
                _csv_safe(item.get("category")),
                _csv_safe(item.get("severity")),
                _csv_safe(item.get("merchant")),
                _csv_safe(item.get("transaction_date")),
                _csv_safe(item.get("previous_amount")),
                _csv_safe(item.get("current_amount")),
                _csv_safe(item.get("percentage_change")),
                _csv_safe(item.get("anomaly_score")),
                _csv_safe(item.get("reason")),
                _csv_safe(item.get("suggested_action")),
            ]
        )
    return buf.getvalue().encode("utf-8-sig")


def generate_anomalies_pdf(data: dict[str, Any]) -> bytes:
    """Generate a formatted executive PDF report of price increases, anomalies, and duplicates."""
    summary = data.get("summary") or {}
    alerts = (
        list(data.get("price_increases") or [])
        + list(data.get("anomalies") or [])
        + list(data.get("duplicate_payments") or [])
    )

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "Price Increase & Anomaly Detection Report", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(
        0,
        6,
        "Smart Fintech Agent - AI-Powered Recurring Payment & E-Mandate Management",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(4)

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "Executive Summary", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    for line in (
        f"Transactions Analyzed: {data.get('total_transactions_analyzed', 0)}",
        f"Total Alerts: {summary.get('total_alerts', 0)}",
        f"  - Price Increases: {summary.get('price_increases', 0)}",
        f"  - ML Anomalies (Isolation Forest): {summary.get('anomalies', 0)}",
        f"  - Possible Duplicates: {summary.get('duplicate_payments', 0)}",
        f"Severity Breakdown: High={summary.get('high_severity', 0)}, Medium={summary.get('medium_severity', 0)}, Low={summary.get('low_severity', 0)}",
    ):
        pdf.cell(0, 6, _pdf_safe(line), new_x="LMARGIN", new_y="NEXT")

    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, f"Detected Alerts ({len(alerts)})", new_x="LMARGIN", new_y="NEXT")

    if not alerts:
        pdf.set_font("Helvetica", "I", 10)
        pdf.cell(0, 7, "No alerts detected.", new_x="LMARGIN", new_y="NEXT")
    else:
        for item in alerts[:80]:
            pdf.set_font("Helvetica", "B", 9.5)
            header = (
                f"[{str(item.get('severity', 'Low')).upper()}] {item.get('merchant')} "
                f"({item.get('category')}) | {item.get('transaction_date')} | INR {item.get('current_amount')}"
            )
            pdf.multi_cell(0, 5.5, _pdf_safe(header), new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", "", 8.5)
            pdf.multi_cell(0, 4.5, _pdf_safe(f"Reason: {item.get('reason')}"), new_x="LMARGIN", new_y="NEXT")
            if item.get("suggested_action"):
                pdf.multi_cell(
                    0,
                    4.5,
                    _pdf_safe(f"Suggested Action: {item.get('suggested_action')}"),
                    new_x="LMARGIN",
                    new_y="NEXT",
                )
            pdf.ln(2)

    return bytes(pdf.output())


class LLMInvestigationReport(BaseModel):
    summary: str
    pricing_context: str
    evidence_points: list[str] = Field(default_factory=list)
    recommended_action: str


class _InvestigationLoopState(TypedDict):
    messages: Annotated[list[Any], add_messages]
    rounds: int


def _resolve_public_provider_query(merchant: str) -> str | None:
    cleaned = re.sub(r"\s*\([^)]*\)\s*$", "", merchant.strip()).lower()
    for key, label in _SAFE_PUBLIC_PROVIDERS.items():
        if key in cleaned:
            return f"{label} subscription plan price increase latest"
    return None


def _tavily_search_public_pricing(merchant: str) -> dict[str, Any]:
    """Query Tavily strictly for recognized public subscription providers (no PII or raw narrations)."""
    api_key = settings.tavily_api_key.strip()
    if not api_key:
        return {"available": False, "query": None, "results": [], "note": "TAVILY_API_KEY not configured."}

    query = _resolve_public_provider_query(merchant)
    if not query:
        return {
            "available": True,
            "query": None,
            "results": [],
            "note": f"Skipped web search: '{merchant}' is not in the recognized public subscription list.",
        }

    try:
        with httpx.Client(timeout=12.0) as client:
            resp = client.post(
                "https://api.tavily.com/search",
                json={
                    "api_key": api_key,
                    "query": query,
                    "search_depth": "basic",
                    "max_results": 3,
                    "include_answer": False,
                },
            )
            resp.raise_for_status()
            payload = resp.json()
            results = [
                {
                    "title": str(r.get("title") or "")[:160],
                    "url": str(r.get("url") or ""),
                    "snippet": str(r.get("content") or "")[:300],
                }
                for r in (payload.get("results") or [])[:3]
                if r.get("url")
            ]
            return {"available": True, "query": query, "results": results, "note": "Public web results retrieved via Tavily."}
    except Exception as exc:
        _logger.warning("Tavily pricing search failed (%s).", type(exc).__name__)
        return {
            "available": False,
            "query": query,
            "results": [],
            "note": f"Tavily search unavailable ({type(exc).__name__}).",
        }


def run_anomaly_investigation(
    db: Session,
    user_id: UUID,
    alert: dict[str, Any],
) -> dict[str, Any]:
    """Run LangGraph @tool + ToolNode investigation using historical Neon charges + Tavily + Gemini."""
    merchant = str(alert.get("merchant") or "").strip()
    merchant_lower = merchant.lower()

    # Load user's historical debits for this merchant (scoped strictly to user_id)
    user_txns = get_user_transactions(db, user_id=user_id)
    matched = [
        tx
        for tx in user_txns
        if tx.transaction_type == "DEBIT"
        and (
            (tx.merchant_name or "").strip().lower() == merchant_lower
            or merchant_lower in (tx.merchant_name or tx.description).lower()
        )
    ]
    amounts = [float(Decimal(str(tx.amount))) for tx in matched]
    history_stats = {
        "merchant": merchant,
        "charge_count": len(matched),
        "min_amount_inr": round(min(amounts), 2) if amounts else None,
        "max_amount_inr": round(max(amounts), 2) if amounts else None,
        "median_amount_inr": round(float(median(amounts)), 2) if amounts else None,
        "recent_charges": [
            {"date": tx.transaction_date.isoformat(), "amount_inr": f"{tx.amount:.2f}"}
            for tx in matched[-8:]
        ],
    }

    tavily_cache: dict[str, Any] = {}

    @tool
    def check_historical_merchant_charges() -> str:
        """Inspect the user's historical debit charges and median/min/max amounts for this merchant."""
        return json.dumps(history_stats)

    @tool
    def search_official_pricing() -> str:
        """Search public official subscription pricing and recent price-hike notices via Tavily."""
        if "data" not in tavily_cache:
            tavily_cache["data"] = _tavily_search_public_pricing(merchant)
        return json.dumps(tavily_cache["data"])

    tools = [check_historical_merchant_charges, search_official_pricing]
    tools_used: list[str] = []

    fallback_sources = []
    if not settings.gemini_api_key.strip():
        t_res = _tavily_search_public_pricing(merchant)
        tavily_cache["data"] = t_res
        fallback_sources = t_res.get("results", [])
        return {
            "merchant": merchant,
            "category": alert.get("category"),
            "severity": alert.get("severity"),
            "analysis_source": "deterministic_fallback",
            "tools_used": ["check_historical_merchant_charges", "search_official_pricing"],
            "history": history_stats,
            "sources": fallback_sources,
            "summary": alert.get("reason") or "Evidence summary generated without LLM.",
            "pricing_context": t_res.get("note") or "",
            "evidence_points": [
                f"{history_stats['charge_count']} historical charge(s) found for {merchant}.",
            ],
            "recommended_action": alert.get("suggested_action") or "Review this charge on your statement.",
        }

    system_prompt = (
        "You are AI Agent 2 (Price Increase & Anomaly Investigator). "
        "Use the provided tools to check the user's historical merchant charges and search public "
        "pricing notices via Tavily. Never confirm fraud or accuse a merchant of unauthorized billing; "
        "explain what the historical evidence and public pricing results show clearly."
    )

    try:
        llm = ChatGoogleGenerativeAI(
            model=settings.gemini_model,
            google_api_key=settings.gemini_api_key,
            temperature=0.2,
            timeout=20,
            max_retries=1,
        )
        llm_with_tools = llm.bind_tools(tools)
        tool_node = ToolNode(tools)

        def _agent_node(loop_state: _InvestigationLoopState) -> dict[str, Any]:
            response = llm_with_tools.invoke(loop_state["messages"])
            if isinstance(response, AIMessage) and response.tool_calls:
                for tc in response.tool_calls:
                    name = tc.get("name")
                    if name and name not in tools_used:
                        tools_used.append(name)
            return {"messages": [response], "rounds": loop_state["rounds"] + 1}

        def _should_continue(loop_state: _InvestigationLoopState) -> str:
            last = loop_state["messages"][-1]
            if isinstance(last, AIMessage) and last.tool_calls and loop_state["rounds"] < 1:
                return "tools"
            return END

        graph = StateGraph(_InvestigationLoopState)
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
                            f"Investigate this flagged alert for {merchant}: "
                            f"category={alert.get('category')}, severity={alert.get('severity')}, "
                            f"date={alert.get('transaction_date')}, previous_inr={alert.get('previous_amount')}, "
                            f"current_inr={alert.get('current_amount')}, pct_change={alert.get('percentage_change')}. "
                            "Call BOTH tools to inspect history and public pricing."
                        )
                    ),
                ],
                "rounds": 0,
            }
        )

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

        structured_llm = llm.with_structured_output(LLMInvestigationReport)
        report: LLMInvestigationReport = structured_llm.invoke(
            [
                SystemMessage(content=system_prompt),
                HumanMessage(
                    content=(
                        f"Alert metadata: {json.dumps(alert)}\n"
                        f"Verified LangGraph ToolNode outputs: {json.dumps(tool_outputs)}\n"
                        "Return the structured LLMInvestigationReport JSON."
                    )
                ),
            ]
        )

        sources = (tavily_cache.get("data") or {}).get("results", [])
        return {
            "merchant": merchant,
            "category": alert.get("category"),
            "severity": alert.get("severity"),
            "analysis_source": "gemini_langgraph",
            "tools_used": tools_used,
            "history": history_stats,
            "sources": sources,
            "summary": report.summary,
            "pricing_context": report.pricing_context,
            "evidence_points": report.evidence_points,
            "recommended_action": report.recommended_action,
        }
    except Exception as exc:
        _logger.warning("Anomaly investigation fallback triggered (%s).", type(exc).__name__)
        sources = (tavily_cache.get("data") or {}).get("results", [])
        return {
            "merchant": merchant,
            "category": alert.get("category"),
            "severity": alert.get("severity"),
            "analysis_source": "deterministic_fallback",
            "tools_used": tools_used or ["check_historical_merchant_charges"],
            "history": history_stats,
            "sources": sources,
            "summary": alert.get("reason") or "Evidence summary generated without LLM.",
            "pricing_context": (tavily_cache.get("data") or {}).get("note") or "",
            "evidence_points": [
                f"{history_stats['charge_count']} historical charge(s) found for {merchant}.",
            ],
            "recommended_action": alert.get("suggested_action") or "Review this charge on your statement.",
        }
