"""Module 9: Central Multi-Agent Investigation & Orchestration (LangGraph).

Architecture: Deterministic Fan-Out + Single Gemini Synthesis.
- 4 fast Python agent nodes gather verified, user-scoped evidence from existing backend
  services (Transaction, Subscription, Anomaly + optional allowlisted Tavily, Mandate).
- 1 Reporting Agent (Gemini 3.5 Flash Lite) synthesizes all evidence into a single
  grounded explanation, with deterministic fallback if Gemini is unavailable.
- Every node records {agent, status, summary, duration_ms} in agent_trace.
"""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import logging
import re
from statistics import median
import time
from typing import Any, TypedDict
from uuid import UUID

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.services.anomaly_agent import _tavily_search_public_pricing
from app.services.anomaly_service import run_user_anomaly_detection
from app.services.mandate_service import (
    _MANDATE_DISCLAIMER,
    detect_payment_rail,
    list_user_mandate_signals,
)
from app.services.optimization_engine import analyze_cost_optimization
from app.services.prediction_service import get_user_upcoming_predictions
from app.services.subscription_service import run_user_subscription_detection
from app.services.transaction_service import get_user_transactions

_logger = logging.getLogger(__name__)

_AMOUNT_PATTERN = re.compile(
    r"(?:₹|rs\.?|inr)?\s*(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?",
    re.IGNORECASE,
)

_KNOWN_MERCHANT_HINTS = (
    "netflix",
    "spotify",
    "amazon prime",
    "prime video",
    "disney",
    "hotstar",
    "youtube",
    "google one",
    "icloud",
    "apple icloud",
    "dropbox",
    "microsoft 365",
    "adobe",
    "cult.fit",
    "cultfit",
    "swiggy",
    "zomato",
    "lic",
    "jio",
    "airtel",
)


class OrchestratorReport(BaseModel):
    answer: str
    evidence_points: list[str] = Field(default_factory=list)
    recommended_action: str


class OrchestratorState(TypedDict, total=False):
    query: str
    parsed_query: dict[str, Any]
    primary_merchant: str | None
    matched_transactions: list[dict[str, Any]]
    transaction_findings: dict[str, Any]
    subscription_findings: dict[str, Any]
    anomaly_findings: dict[str, Any]
    mandate_findings: dict[str, Any]
    sources: list[dict[str, str]]
    agent_trace: list[dict[str, Any]]
    analysis_source: str
    answer: str
    evidence_points: list[str]
    recommended_action: str


def _parse_query(query: str) -> dict[str, Any]:
    text = (query or "").strip()
    lower = text.lower()

    intent = "general"
    if any(k in lower for k in ("overlap", "duplicate subscription", "save", "cost", "optimize", "cancel")):
        intent = "overlaps"
    elif any(k in lower for k in ("due", "upcoming", "next payment", "forecast", "renew")):
        intent = "upcoming"
    elif any(k in lower for k in ("why", "deduct", "charged", "debit", "unrecognized", "increase", "spike")):
        intent = "explain_charge"

    amount: str | None = None
    for match in _AMOUNT_PATTERN.finditer(text):
        # Skip 4-digit year numbers like 2025/2026 unless preceded by currency symbol
        raw_num = match.group(1).replace(",", "")
        full_tok = match.group(0).strip().lower()
        has_currency = any(sym in full_tok for sym in ("₹", "rs", "inr"))
        if not has_currency and len(raw_num) == 4 and raw_num.startswith(("19", "20")):
            continue
        dec_part = match.group(2)
        candidate = f"{raw_num}.{dec_part}" if dec_part else raw_num
        try:
            val = Decimal(candidate)
            if val > 0:
                amount = str(val.quantize(Decimal("0.01")))
                break
        except InvalidOperation:
            continue

    merchant_hint: str | None = None
    for hint in _KNOWN_MERCHANT_HINTS:
        if hint in lower:
            merchant_hint = hint
            break

    return {
        "intent": intent,
        "amount_inr": amount,
        "merchant_hint": merchant_hint,
    }


def _serialize_tx(tx: Any) -> dict[str, Any]:
    rail_info = detect_payment_rail(tx.description or "")
    return {
        "id": str(tx.id),
        "transaction_date": tx.transaction_date.isoformat(),
        "merchant": tx.merchant_name or "Unknown",
        "description": tx.description,
        "amount": f"{tx.amount:.2f}",
        "rail_detected": rail_info["rail_detected"],
    }


def _build_deterministic_report(state: OrchestratorState) -> tuple[str, list[str], str]:
    matched = state.get("matched_transactions") or []
    sub_f = state.get("subscription_findings") or {}
    anom_f = state.get("anomaly_findings") or {}
    mand_f = state.get("mandate_findings") or {}
    parsed = state.get("parsed_query") or {}

    parts: list[str] = []
    evidence: list[str] = []

    if matched:
        top = matched[0]
        parts.append(
            f"Found {len(matched)} matching debit(s) — most recently INR {top['amount']} to "
            f"{top['merchant']} on {top['transaction_date']} ({top['rail_detected']} rail)."
        )
        evidence.append(f"Transaction match: INR {top['amount']} on {top['transaction_date']} to {top['merchant']}.")
    elif parsed.get("amount_inr"):
        parts.append(f"No debit transaction matching INR {parsed['amount_inr']} was found in the selected scope.")
    else:
        parts.append("Reviewed your transactions, recurring subscriptions, anomalies, and mandate rail signals.")

    matched_subs = sub_f.get("matched_subscriptions") or []
    if matched_subs:
        s0 = matched_subs[0]
        parts.append(
            f"{s0['merchant']} is detected as a {s0.get('frequency') or 'recurring'} subscription "
            f"(latest INR {s0.get('latest_amount')})."
        )
        evidence.append(f"Recurring subscription detected: {s0['merchant']} ({s0.get('frequency')}).")
    elif sub_f.get("total_subscriptions", 0) > 0:
        evidence.append(f"{sub_f['total_subscriptions']} recurring subscription(s) active in this scope.")

    matched_alerts = anom_f.get("matched_alerts") or []
    if matched_alerts:
        a0 = matched_alerts[0]
        parts.append(f"Flagged alert ({a0['category']}, {a0['severity']}): {a0['reason']}")
        evidence.append(f"Anomaly flag: {a0['category']} ({a0['severity']}) for {a0['merchant']}.")

    if mand_f.get("note"):
        parts.append(str(mand_f["note"]))
        evidence.append(
            f"Mandate rail: {mand_f.get('rail_detected', 'UNKNOWN')} "
            "(no live bank/NPCI mandate registry connected)."
        )

    action = (
        "Review this charge in your Transactions and Anomaly Detection pages, and confirm "
        "whether you recognize the merchant or plan change."
    )
    if matched_alerts and matched_alerts[0].get("suggested_action"):
        action = str(matched_alerts[0]["suggested_action"])

    return " ".join(parts), evidence, action


def run_multi_agent_orchestration(
    db: Session,
    user_id: UUID,
    query: str,
    upload_id: UUID | None = None,
    enable_tavily: bool = True,
) -> dict[str, Any]:
    """Coordinate all 5 specialized roles via LangGraph and return one grounded response."""
    started_at = datetime.now(timezone.utc)
    t_overall = time.perf_counter()

    # Load user's transactions once (strictly scoped to user_id and optional upload_id)
    all_txns = get_user_transactions(db, user_id=user_id)
    if upload_id is not None:
        all_txns = [tx for tx in all_txns if tx.upload_id == upload_id]
    debits = [tx for tx in all_txns if tx.transaction_type == "DEBIT"]

    parsed = _parse_query(query)

    def _transaction_node(state: OrchestratorState) -> dict[str, Any]:
        t0 = time.perf_counter()
        target_amt = Decimal(parsed["amount_inr"]) if parsed.get("amount_inr") else None
        m_hint = parsed.get("merchant_hint")

        matched = []
        for tx in debits:
            amt_ok = target_amt is None or abs(Decimal(str(tx.amount)) - target_amt) <= Decimal("0.01")
            m_text = f"{tx.merchant_name or ''} {tx.description or ''}".lower()
            m_ok = m_hint is None or m_hint in m_text
            if (target_amt is not None or m_hint is not None) and amt_ok and m_ok:
                matched.append(tx)

        # Fallback: sort newest first
        matched.sort(key=lambda t: t.transaction_date, reverse=True)
        selected = matched[:5] if matched else []
        primary = (selected[0].merchant_name or "").strip() if selected else None

        if not primary and m_hint:
            primary = m_hint.title()

        hist_amounts = [
            float(Decimal(str(tx.amount)))
            for tx in debits
            if primary and primary.lower() in f"{tx.merchant_name or ''} {tx.description or ''}".lower()
        ]
        findings = {
            "total_debits_scanned": len(debits),
            "matched_count": len(matched),
            "primary_merchant": primary,
            "history_charge_count": len(hist_amounts),
            "history_min_inr": round(min(hist_amounts), 2) if hist_amounts else None,
            "history_median_inr": round(float(median(hist_amounts)), 2) if hist_amounts else None,
            "history_max_inr": round(max(hist_amounts), 2) if hist_amounts else None,
        }
        trace = list(state.get("agent_trace") or [])
        trace.append(
            {
                "agent": "Transaction Analysis Agent",
                "status": "completed",
                "summary": (
                    f"Matched {len(matched)} debit(s) across {len(debits)} transactions"
                    + (f" (merchant: {primary})." if primary else ".")
                ),
                "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
            }
        )
        return {
            "primary_merchant": primary,
            "matched_transactions": [_serialize_tx(tx) for tx in selected],
            "transaction_findings": findings,
            "agent_trace": trace,
        }

    def _subscription_node(state: OrchestratorState) -> dict[str, Any]:
        t0 = time.perf_counter()
        sub_report = run_user_subscription_detection(db, user_id=user_id, upload_id=upload_id)
        subs = list(sub_report.get("subscriptions") or [])
        primary = (state.get("primary_merchant") or "").lower()

        matched_subs = []
        for s in subs:
            name = str(s.get("merchant") or s.get("merchant_name") or "").strip()
            if primary and (primary in name.lower() or name.lower().split(" (", 1)[0] in primary):
                matched_subs.append(
                    {
                        "merchant": name,
                        "frequency": s.get("frequency"),
                        "category": s.get("category"),
                        "latest_amount": str(s.get("latest_amount")) if s.get("latest_amount") is not None else None,
                        "status": s.get("status"),
                    }
                )

        freq_counts: dict[str, int] = {}
        by_frequency: dict[str, list[dict[str, Any]]] = {}
        for s in subs:
            freq = str(s.get("frequency") or "unknown").strip().lower()
            freq_counts[freq] = freq_counts.get(freq, 0) + 1
            entry = {
                "merchant": str(s.get("merchant") or s.get("merchant_name") or ""),
                "frequency": freq,
                "category": s.get("category"),
                "latest_amount": str(s.get("latest_amount")) if s.get("latest_amount") is not None else None,
            }
            by_frequency.setdefault(freq, []).append(entry)

        findings = {
            "total_subscriptions": len(subs),
            "frequency_counts": freq_counts,
            "weekly_subscriptions": by_frequency.get("weekly", []),
            "biweekly_subscriptions": by_frequency.get("biweekly", []),
            "monthly_subscriptions": by_frequency.get("monthly", []),
            "yearly_subscriptions": by_frequency.get("yearly", []),
            "matched_subscriptions": matched_subs[:3],
            "sample_subscriptions": [
                {
                    "merchant": str(s.get("merchant") or s.get("merchant_name") or ""),
                    "frequency": s.get("frequency"),
                    "latest_amount": str(s.get("latest_amount")) if s.get("latest_amount") is not None else None,
                }
                for s in subs[:5]
            ],
        }
        trace = list(state.get("agent_trace") or [])
        trace.append(
            {
                "agent": "Subscription Detection Agent",
                "status": "completed",
                "summary": (
                    f"Matched {len(matched_subs)} recurring group(s) out of {len(subs)} total subscription(s)."
                ),
                "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
            }
        )
        return {"subscription_findings": findings, "agent_trace": trace}

    def _anomaly_node(state: OrchestratorState) -> dict[str, Any]:
        t0 = time.perf_counter()
        anom_report = run_user_anomaly_detection(db, user_id=user_id, upload_id=upload_id)
        all_alerts = (
            list(anom_report.get("price_increases") or [])
            + list(anom_report.get("anomalies") or [])
            + list(anom_report.get("duplicate_payments") or [])
        )
        primary = (state.get("primary_merchant") or "").lower()
        target_amt = Decimal(parsed["amount_inr"]) if parsed.get("amount_inr") else None

        matched_alerts = []
        for a in all_alerts:
            a_merch = str(a.get("merchant") or "").lower()
            a_amt = a.get("current_amount")
            merch_hit = bool(primary and (primary in a_merch or a_merch in primary))
            amt_hit = False
            if target_amt is not None and a_amt is not None:
                try:
                    amt_hit = abs(Decimal(str(a_amt)) - target_amt) <= Decimal("0.01")
                except InvalidOperation:
                    amt_hit = False
            if merch_hit or amt_hit:
                matched_alerts.append(a)

        sources: list[dict[str, str]] = []
        tavily_note = "Skipped (no matching public subscription merchant)."
        if enable_tavily and state.get("primary_merchant") and matched_alerts and settings.tavily_api_key.strip():
            t_res = _tavily_search_public_pricing(str(state["primary_merchant"]))
            sources = list(t_res.get("results") or [])
            tavily_note = str(t_res.get("note") or "")

        findings = {
            "total_alerts": len(all_alerts),
            "matched_alerts": [
                {
                    "merchant": a.get("merchant"),
                    "category": a.get("category"),
                    "severity": a.get("severity"),
                    "transaction_date": a.get("transaction_date"),
                    "current_amount": a.get("current_amount"),
                    "previous_amount": a.get("previous_amount"),
                    "reason": a.get("reason"),
                    "suggested_action": a.get("suggested_action"),
                }
                for a in matched_alerts[:5]
            ],
            "tavily_note": tavily_note,
        }
        trace = list(state.get("agent_trace") or [])
        trace.append(
            {
                "agent": "Anomaly Investigation Agent",
                "status": "completed",
                "summary": (
                    f"Found {len(matched_alerts)} matching alert(s) out of {len(all_alerts)} total"
                    + (f" (+{len(sources)} Tavily source(s))." if sources else ".")
                ),
                "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
            }
        )
        return {"anomaly_findings": findings, "sources": sources, "agent_trace": trace}

    def _mandate_node(state: OrchestratorState) -> dict[str, Any]:
        t0 = time.perf_counter()
        matched = state.get("matched_transactions") or []
        if matched:
            rail_counts: dict[str, int] = {}
            any_signal = False
            note = ""
            for tx in matched:
                info = detect_payment_rail(tx.get("description") or "")
                r = info["rail_detected"]
                rail_counts[r] = rail_counts.get(r, 0) + 1
                if info["autopay_signal"]:
                    any_signal = True
                    note = info["note"]
                elif not note:
                    note = info["note"]
            primary_rail = max(rail_counts, key=rail_counts.get)
            findings = {
                "merchant": state.get("primary_merchant"),
                "rail_detected": primary_rail,
                "autopay_signal": any_signal,
                "autopay_confirmed": False,
                "mandate_registry_connected": False,
                "limit_check_available": False,
                "note": note,
            }
        else:
            findings = {
                "merchant": state.get("primary_merchant"),
                "rail_detected": "UNKNOWN",
                "autopay_signal": False,
                "autopay_confirmed": False,
                "mandate_registry_connected": False,
                "limit_check_available": False,
                "note": _MANDATE_DISCLAIMER,
            }

        trace = list(state.get("agent_trace") or [])
        if matched:
            mandate_summary = (
                f"Detected {findings['rail_detected']} rail"
                + (
                    " (possible autopay signal in narration; limits not verifiable from statement)."
                    if findings["autopay_signal"]
                    else " (no explicit autopay marker; bank mandate registry not connected)."
                )
            )
        else:
            mandate_summary = (
                "Skipped — no specific debit targeted by this query "
                "(rail tags are checked when investigating a charge or merchant)."
            )
        trace.append(
            {
                "agent": "Mandate Monitoring Agent",
                "status": "completed" if matched else "skipped",
                "summary": mandate_summary,
                "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
            }
        )
        return {"mandate_findings": findings, "agent_trace": trace}

    def _reporting_node(state: OrchestratorState) -> dict[str, Any]:
        t0 = time.perf_counter()
        fallback_answer, fallback_evidence, fallback_action = _build_deterministic_report(state)
        trace = list(state.get("agent_trace") or [])

        if not settings.gemini_api_key.strip():
            trace.append(
                {
                    "agent": "Financial Reporting Agent",
                    "status": "completed",
                    "summary": "Synthesized deterministic report (GEMINI_API_KEY not configured).",
                    "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
                }
            )
            return {
                "analysis_source": "deterministic_fallback",
                "answer": fallback_answer,
                "evidence_points": fallback_evidence,
                "recommended_action": fallback_action,
                "agent_trace": trace,
            }

        system_prompt = (
            "You are the Financial Reporting Agent inside a Multi-Agent Fintech Orchestrator. "
            "Combine ONLY the verified JSON evidence from the Transaction, Subscription, Anomaly, "
            "and Mandate agents into one concise, honest explanation in plain English. "
            "Always format currency in Indian Rupees (₹ or INR), NEVER use $ or USD. "
            "NEVER output raw JSON field names like 'mandate_registry_connected is false'. "
            "Never invent transactions, amounts, or mandate limits. "
            "When the user asks how many recurring transactions have a given frequency (e.g. weekly, "
            "monthly, yearly), answer directly using subscription_findings.frequency_counts and list "
            "the matching merchant names. "
            "When investigating a specific charge or merchant (matched_transactions is non-empty), "
            "add one brief sentence noting that active AutoPay and mandate limits cannot be "
            "confirmed from a standard bank statement alone."
        )
        evidence_payload = {
            "query": state.get("query"),
            "parsed_query": state.get("parsed_query"),
            "transaction_findings": state.get("transaction_findings"),
            "matched_transactions": state.get("matched_transactions"),
            "subscription_findings": state.get("subscription_findings"),
            "anomaly_findings": state.get("anomaly_findings"),
            "mandate_findings": state.get("mandate_findings"),
            "public_sources_count": len(state.get("sources") or []),
        }
        try:
            llm = ChatGoogleGenerativeAI(
                model=settings.gemini_model,
                google_api_key=settings.gemini_api_key,
                temperature=0.2,
                timeout=20,
                max_retries=1,
            )
            structured_llm = llm.with_structured_output(OrchestratorReport)
            report: OrchestratorReport = structured_llm.invoke(
                [
                    SystemMessage(content=system_prompt),
                    HumanMessage(
                        content=(
                            f"Verified multi-agent findings:\n{json.dumps(evidence_payload)}\n"
                            "Return the structured OrchestratorReport JSON."
                        )
                    ),
                ]
            )
            trace.append(
                {
                    "agent": "Financial Reporting Agent",
                    "status": "completed",
                    "summary": "Synthesized final explanation via Gemini 3.5 Flash Lite.",
                    "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
                }
            )
            return {
                "analysis_source": "gemini_multi_agent",
                "answer": report.answer,
                "evidence_points": report.evidence_points,
                "recommended_action": report.recommended_action,
                "agent_trace": trace,
            }
        except Exception as exc:
            _logger.warning("Orchestrator reporting fallback triggered (%s).", type(exc).__name__)
            trace.append(
                {
                    "agent": "Financial Reporting Agent",
                    "status": "fallback",
                    "summary": f"Used deterministic report fallback ({type(exc).__name__}).",
                    "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
                }
            )
            return {
                "analysis_source": "deterministic_fallback",
                "answer": fallback_answer,
                "evidence_points": fallback_evidence,
                "recommended_action": fallback_action,
                "agent_trace": trace,
            }

    graph = StateGraph(OrchestratorState)
    graph.add_node("transaction_agent", _transaction_node)
    graph.add_node("subscription_agent", _subscription_node)
    graph.add_node("anomaly_agent", _anomaly_node)
    graph.add_node("mandate_agent", _mandate_node)
    graph.add_node("reporting_agent", _reporting_node)

    graph.add_edge(START, "transaction_agent")
    graph.add_edge("transaction_agent", "subscription_agent")
    graph.add_edge("subscription_agent", "anomaly_agent")
    graph.add_edge("anomaly_agent", "mandate_agent")
    graph.add_edge("mandate_agent", "reporting_agent")
    graph.add_edge("reporting_agent", END)

    final_state = graph.compile().invoke(
        {
            "query": query.strip(),
            "parsed_query": parsed,
            "agent_trace": [],
            "sources": [],
        }
    )

    completed_at = datetime.now(timezone.utc)
    return {
        "query": query.strip(),
        "parsed_query": parsed,
        "analysis_source": final_state.get("analysis_source", "deterministic_fallback"),
        "started_at": started_at.isoformat(),
        "completed_at": completed_at.isoformat(),
        "total_duration_ms": round((time.perf_counter() - t_overall) * 1000, 1),
        "answer": final_state.get("answer", ""),
        "evidence_points": final_state.get("evidence_points", []),
        "recommended_action": final_state.get("recommended_action", ""),
        "matched_transactions": final_state.get("matched_transactions", []),
        "mandate_findings": final_state.get("mandate_findings", {}),
        "agent_trace": final_state.get("agent_trace", []),
        "sources": final_state.get("sources", []),
        "disclaimer": _MANDATE_DISCLAIMER,
    }


def generate_multi_agent_insights(
    db: Session,
    user_id: UUID,
    upload_id: UUID | None = None,
) -> dict[str, Any]:
    """Build cross-agent executive insights combining Subscriptions, Predictions, Anomalies, Cost Optimization, and Mandate signals."""
    t_overall = time.perf_counter()
    started_at = datetime.now(timezone.utc)
    trace: list[dict[str, Any]] = []

    # 1. Predictions + Recurring summary
    t0 = time.perf_counter()
    pred_data = get_user_upcoming_predictions(db, user_id=user_id, upload_id=upload_id)
    pred_summary = pred_data.get("summary") or {}
    predictions = list(pred_data.get("predictions") or [])
    trace.append(
        {
            "agent": "Subscription & Prediction Agent",
            "status": "completed",
            "summary": (
                f"{pred_data.get('total_tracked', 0)} tracked recurring item(s); "
                f"INR {pred_summary.get('due_7_days_total', '0.00')} due in 7d."
            ),
            "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
        }
    )

    # 2. Cost Optimization
    t0 = time.perf_counter()
    opt_data = analyze_cost_optimization(db, user_id=user_id, upload_id=upload_id)
    overlaps = list(opt_data.get("overlapping_groups") or [])
    potentially_unused = list(opt_data.get("potentially_unused") or [])
    trace.append(
        {
            "agent": "Cost Optimization Agent",
            "status": "completed",
            "summary": (
                f"{len(overlaps)} overlap group(s), "
                f"est. INR {opt_data.get('estimated_monthly_savings', '0.00')}/mo savings."
            ),
            "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
        }
    )

    # 3. Anomaly Detection
    t0 = time.perf_counter()
    anom_data = run_user_anomaly_detection(db, user_id=user_id, upload_id=upload_id)
    anom_summary = anom_data.get("summary") or {}
    price_increases = list(anom_data.get("price_increases") or [])
    duplicate_payments = list(anom_data.get("duplicate_payments") or [])
    trace.append(
        {
            "agent": "Anomaly Detection Agent",
            "status": "completed",
            "summary": (
                f"{anom_summary.get('total_alerts', 0)} alert(s) "
                f"({anom_summary.get('price_increases', 0)} price hike(s), "
                f"{anom_summary.get('duplicate_payments', 0)} possible duplicate(s))."
            ),
            "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
        }
    )

    # 4. Mandate Rail Signals (honest, non-blocking helper)
    t0 = time.perf_counter()
    mandate_data = list_user_mandate_signals(db, user_id=user_id, upload_id=upload_id)
    trace.append(
        {
            "agent": "Mandate Signal Helper",
            "status": "completed",
            "summary": (
                f"{mandate_data.get('autopay_signal_count', 0)} autopay rail hint(s) across "
                f"{mandate_data.get('total_recurring_checked', 0)} recurring merchant(s) "
                "(registry_connected=False)."
            ),
            "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
        }
    )

    # Cross-agent insight synthesis (deterministic structured cards)
    insights: list[dict[str, Any]] = []
    priority_actions: list[str] = []

    overlap_merchants: set[str] = set()
    for grp in overlaps:
        for sub in grp.get("subscriptions") or []:
            name = str(sub.get("merchant") or "").strip().lower()
            if name:
                overlap_merchants.add(name)

    # Card A: Price Hike + Overlap Warning
    for pi in price_increases[:2]:
        m_name = str(pi.get("merchant") or "Merchant")
        pct = pi.get("percentage_change")
        is_overlapping = m_name.lower() in overlap_merchants
        title = (
            f"{m_name}: Price Hike + Overlap"
            if is_overlapping
            else f"{m_name}: Recurring Price Increase"
        )
        desc = (
            f"Increased from INR {pi.get('previous_amount')} to INR {pi.get('current_amount')}"
            + (f" (+{float(pct):.1f}%)." if pct is not None else ".")
        )
        if is_overlapping:
            desc += " This service also overlaps with another subscription in the same category."
        insights.append(
            {
                "id": f"pi-{m_name.lower()}",
                "type": "price_hike_overlap" if is_overlapping else "price_hike",
                "severity": str(pi.get("severity") or "High"),
                "title": title,
                "description": desc,
                "sources": ["Anomaly", "Cost Optimization"] if is_overlapping else ["Anomaly", "Subscriptions"],
            }
        )
        priority_actions.append(
            f"Verify the {m_name} price change (INR {pi.get('previous_amount')} → INR {pi.get('current_amount')})."
        )

    # Card B: Upcoming High-Risk / Soon Renewal
    flagged_merchants = {str(a.get("merchant") or "").lower() for a in price_increases}
    due_soon = [p for p in predictions if p.get("days_until_due") is not None and 0 <= int(p["days_until_due"]) <= 14]
    due_soon.sort(key=lambda p: int(p.get("days_until_due", 99)))
    if due_soon:
        p0 = due_soon[0]
        p_merch = str(p0.get("merchant") or "Subscription")
        has_flag = p_merch.lower() in flagged_merchants
        insights.append(
            {
                "id": f"due-{p_merch.lower()}",
                "type": "upcoming_renewal",
                "severity": "High" if has_flag else "Medium",
                "title": f"Upcoming Renewal: {p_merch} (in {p0.get('days_until_due')}d)",
                "description": (
                    f"Expected INR {p0.get('predicted_amount')} on {p0.get('next_expected_date')} "
                    f"({p0.get('frequency')})."
                    + (" Prior price-increase flag exists." if has_flag else "")
                ),
                "sources": ["Predictions", "Anomaly"] if has_flag else ["Predictions", "Subscriptions"],
            }
        )
        priority_actions.append(
            f"Review upcoming {p_merch} renewal of INR {p0.get('predicted_amount')} due in {p0.get('days_until_due')} day(s)."
        )

    # Card C: Cost Optimization / Budget Gap
    est_savings = Decimal(str(opt_data.get("estimated_monthly_savings") or "0.00"))
    budget_gap = opt_data.get("budget_gap_monthly")
    if overlaps or (budget_gap is not None and Decimal(str(budget_gap)) > 0):
        desc_parts = []
        if overlaps:
            desc_parts.append(f"{len(overlaps)} overlapping subscription group(s) detected.")
        if budget_gap is not None and Decimal(str(budget_gap)) > 0:
            desc_parts.append(f"Recurring spend exceeds your target budget by INR {budget_gap}/mo.")
        desc_parts.append(f"Estimated savings opportunity: INR {est_savings:.2f}/mo (INR {est_savings * 12:.2f}/yr).")
        insights.append(
            {
                "id": "opt-savings",
                "type": "savings_opportunity",
                "severity": "Medium",
                "title": f"Save up to INR {est_savings:.2f}/mo",
                "description": " ".join(desc_parts),
                "sources": ["Cost Optimization", "Subscriptions"],
            }
        )
        priority_actions.append(f"Consolidate overlapping subscriptions to save up to INR {est_savings:.2f}/month.")

    # Card D: Possible Duplicate Payments
    if duplicate_payments:
        insights.append(
            {
                "id": "dup-payments",
                "type": "possible_duplicates",
                "severity": "Medium",
                "title": f"{len(duplicate_payments)} Possible Duplicate Charge(s)",
                "description": "Identical merchant and amount detected within a short window. Verify whether any should be disputed.",
                "sources": ["Transactions", "Anomaly"],
            }
        )

    # Card E: Delayed Renewals
    delayed_count = int(pred_summary.get("potentially_delayed_count") or 0)
    if delayed_count > 0:
        insights.append(
            {
                "id": "delayed-renewals",
                "type": "delayed_renewals",
                "severity": "Low",
                "title": f"{delayed_count} Potentially Delayed Renewal(s)",
                "description": (
                    f"Totaling INR {pred_summary.get('potentially_delayed_total', '0.00')} — "
                    "check whether these subscriptions were paused or changed payment method."
                ),
                "sources": ["Predictions", "Subscriptions"],
            }
        )

    # Snapshot KPIs
    snapshot = {
        "recurring_count": int(opt_data.get("total_recurring_subscriptions") or 0),
        "monthly_recurring_spend": str(opt_data.get("current_monthly_recurring_spend") or "0.00"),
        "annual_recurring_spend": str(opt_data.get("current_annual_recurring_spend") or "0.00"),
        "estimated_monthly_savings": str(est_savings.quantize(Decimal("0.01"))),
        "due_7_days_count": int(pred_summary.get("due_7_days_count") or 0),
        "due_7_days_total": str(pred_summary.get("due_7_days_total") or "0.00"),
        "total_alerts": int(anom_summary.get("total_alerts") or 0),
        "price_increases": int(anom_summary.get("price_increases") or 0),
        "overlapping_groups": len(overlaps),
        "potentially_unused_count": len(potentially_unused),
        "autopay_signal_count": int(mandate_data.get("autopay_signal_count") or 0),
    }

    fallback_headline = (
        f"You have {snapshot['recurring_count']} recurring subscription(s) totaling "
        f"INR {snapshot['monthly_recurring_spend']}/mo (INR {snapshot['annual_recurring_spend']}/yr), "
        f"INR {snapshot['due_7_days_total']} due in the next 7 days, "
        f"{snapshot['price_increases']} price increase(s) flagged, "
        f"and up to INR {snapshot['estimated_monthly_savings']}/mo in potential savings."
    )

    # Single optional Gemini headline synthesis
    t0 = time.perf_counter()
    headline = fallback_headline
    analysis_source = "deterministic_fallback"
    if settings.gemini_api_key.strip() and snapshot["recurring_count"] > 0:
        try:
            llm = ChatGoogleGenerativeAI(
                model=settings.gemini_model,
                google_api_key=settings.gemini_api_key,
                temperature=0.2,
                timeout=20,
                max_retries=1,
            )
            resp = llm.invoke(
                [
                    SystemMessage(
                        content=(
                            "Write a crisp 2-sentence executive financial insight summary using ONLY "
                            "the provided verified JSON snapshot. Always use Indian Rupees (₹ or INR), "
                            "NEVER use $ or USD. Never invent numbers or mandate limits."
                        )
                    ),
                    HumanMessage(content=json.dumps({"snapshot": snapshot, "top_actions": priority_actions[:3]})),
                ]
            )
            text = str(getattr(resp, "content", "") or "").strip()
            if text:
                headline = text
                analysis_source = "gemini_multi_agent"
        except Exception as exc:
            _logger.warning("Executive insights LLM fallback triggered (%s).", type(exc).__name__)

    trace.append(
        {
            "agent": "Financial Reporting Agent",
            "status": "completed",
            "summary": (
                "Generated executive summary via Gemini."
                if analysis_source == "gemini_multi_agent"
                else "Generated deterministic executive summary."
            ),
            "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
        }
    )

    return {
        "analysis_source": analysis_source,
        "started_at": started_at.isoformat(),
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "total_duration_ms": round((time.perf_counter() - t_overall) * 1000, 1),
        "headline_summary": headline,
        "snapshot": snapshot,
        "insights": insights,
        "priority_actions": priority_actions[:5],
        "agent_trace": trace,
        "disclaimer": _MANDATE_DISCLAIMER,
    }
