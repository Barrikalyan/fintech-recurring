import json
import logging
import os
import statistics
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from langchain_core.runnables import RunnableConfig
from sqlalchemy.orm import Session

from agent.prompts import SYSTEM_PROMPT
from agent.schemas import InvestigationNarrative
from agent.state import InvestigationState
from agent.tools import (
    get_duplicate_candidates,
    get_mandate_details,
    get_related_alerts,
    get_subscription_history,
    get_transaction_details,
    get_transaction_history,
    public_provider_name,
    search_provider_pricing,
)
from database.models import AlertRecord

logger = logging.getLogger(__name__)

_CATEGORY_TO_TYPE = {
    "Potential Anomaly": "anomaly",
    "Possible Duplicate": "duplicate",
    "Price Increase": "price_increase",
}


def _db_from_config(config: RunnableConfig) -> Session:
    db = config.get("configurable", {}).get("db")
    if db is None:
        raise RuntimeError("Investigation database session was not provided.")
    return db


def _add_event(state: InvestigationState, event: str) -> List[str]:
    return [*state.get("audit_events", []), event]


def _json_or_default(value: Optional[str], default: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default


def validate_detection(
    state: InvestigationState,
    config: RunnableConfig,
) -> Dict[str, Any]:
    db = _db_from_config(config)
    record = (
        db.query(AlertRecord)
        .filter(AlertRecord.alert_id == state["detection_id"])
        .first()
    )
    if record is None:
        raise LookupError("Detection report was not found.")

    detection_type = _CATEGORY_TO_TYPE.get(record.category)
    if detection_type is None:
        raise ValueError("This alert category cannot be investigated.")
    if detection_type != state["requested_detection_type"]:
        raise ValueError("The requested detection type does not match the stored alert.")

    report = {
        "alert_id": record.alert_id,
        "run_id": record.run_id,
        "merchant": record.merchant,
        "category": record.category,
        "previous_amount": record.previous_amount,
        "current_amount": record.current_amount,
        "increase_amount": record.increase_amount,
        "percentage_change": record.percentage_change,
        "transaction_date": record.transaction_date,
        "severity": record.severity,
        "reason": record.reason,
        "suggested_action": record.suggested_action,
        "related_transaction_ids": _json_or_default(record.related_transaction_ids, []),
        "anomaly_score": record.anomaly_score,
        "metadata": _json_or_default(record.metadata_json, {}),
        "created_at": record.created_at.isoformat() if record.created_at else None,
    }
    return {
        "detection_type": detection_type,
        "detection_report": report,
        "transaction_evidence": [],
        "subscription_evidence": {},
        "mandate_evidence": {},
        "related_alerts": [],
        "external_search_evidence": [],
        "missing_information": [],
        "audit_events": _add_event(state, "loaded_detection"),
    }


def _load_history(state: InvestigationState, db: Session) -> List[Dict[str, Any]]:
    report = state["detection_report"]
    ids = [str(item) for item in report.get("related_transaction_ids", []) if item]
    primary = [
        item
        for item in (get_transaction_details(db, transaction_id) for transaction_id in ids)
        if item is not None
    ]
    history = get_transaction_history(
        db,
        report["merchant"],
        exclude_ids=ids,
    )
    return primary + history


def investigate_anomaly(
    state: InvestigationState,
    config: RunnableConfig,
) -> Dict[str, Any]:
    db = _db_from_config(config)
    report = state["detection_report"]
    evidence = _load_history(state, db)
    mandate = get_mandate_details(db, report["merchant"])
    return {
        "transaction_evidence": evidence,
        "subscription_evidence": get_subscription_history(db, report["merchant"]),
        "mandate_evidence": mandate,
        "related_alerts": get_related_alerts(db, report["merchant"], report["alert_id"]),
        "missing_information": (
            ["No recorded mandate data is available in Module 3."]
            if not mandate["available"]
            else []
        ),
        "audit_events": _add_event(state, f"read_anomaly_evidence:{len(evidence)}"),
    }


def investigate_duplicate(
    state: InvestigationState,
    config: RunnableConfig,
) -> Dict[str, Any]:
    db = _db_from_config(config)
    report = state["detection_report"]
    ids = [str(item) for item in report.get("related_transaction_ids", []) if item]
    candidates = get_duplicate_candidates(db, ids)
    history = get_transaction_history(db, report["merchant"], exclude_ids=ids)
    evidence = candidates + history
    return {
        "transaction_evidence": evidence,
        "subscription_evidence": {},
        "mandate_evidence": {"available": False, "reason": "Not applicable to duplicate comparison."},
        "related_alerts": get_related_alerts(db, report["merchant"], report["alert_id"]),
        "missing_information": [],
        "audit_events": _add_event(state, f"read_duplicate_evidence:{len(evidence)}"),
    }


def investigate_price_increase(
    state: InvestigationState,
    config: RunnableConfig,
) -> Dict[str, Any]:
    db = _db_from_config(config)
    report = state["detection_report"]
    evidence = _load_history(state, db)
    subscription = get_subscription_history(db, report["merchant"])
    mandate = get_mandate_details(db, report["merchant"])
    missing = []
    if not subscription["recorded_subscription_available"]:
        missing.append("No separate subscription record exists; transaction history is used as a proxy.")
    if not mandate["available"]:
        missing.append("No recorded mandate or mandate limit is available in Module 3.")
    return {
        "transaction_evidence": evidence,
        "subscription_evidence": subscription,
        "mandate_evidence": mandate,
        "related_alerts": get_related_alerts(db, report["merchant"], report["alert_id"]),
        "missing_information": missing,
        "audit_events": _add_event(state, f"read_price_evidence:{len(evidence)}"),
    }


def _parse_date(value: Any) -> Optional[date]:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def analyze_evidence(state: InvestigationState) -> Dict[str, Any]:
    report = state["detection_report"]
    evidence = state.get("transaction_evidence", [])
    flagged = [item for item in evidence if item.get("role") != "merchant_history"]
    history = [item for item in evidence if item.get("role") == "merchant_history"]
    currency = str(report.get("metadata", {}).get("currency") or "INR").upper()
    comparison: Dict[str, Any] = {
        "source": "transaction_database",
        "transactions_compared": len(evidence),
        "historical_transaction_count": len(history),
        "currency": currency,
    }
    missing = list(state.get("missing_information", []))
    enough_evidence = False
    completeness_checks: List[bool] = []

    if state["detection_type"] == "anomaly":
        current = flagged[0] if flagged else None
        prior = [
            item for item in history
            if item.get("currency", "INR").upper() == currency
            and current is not None
            and (_parse_date(item.get("date")) or date.min) < (_parse_date(current.get("date")) or date.max)
        ]
        previous_amounts = [float(item["amount"]) for item in prior]
        median = statistics.median(previous_amounts) if previous_amounts else None
        amount = float(current["amount"]) if current else None
        history_dates = sorted(
            parsed_date
            for item in prior
            if (parsed_date := _parse_date(item.get("date"))) is not None
        )
        current_date = _parse_date(current.get("date")) if current else None
        if current_date is not None:
            history_dates.append(current_date)
            history_dates.sort()
        intervals = [
            (right - left).days
            for left, right in zip(history_dates, history_dates[1:])
            if (right - left).days > 0
        ]
        median_interval = statistics.median(intervals) if intervals else None
        comparison.update({
            "current_amount": amount,
            "previous_same_merchant_count": len(prior),
            "median_previous_amount": round(median, 2) if median is not None else None,
            "ratio_to_previous_median": round(amount / median, 3) if amount is not None and median else None,
            "median_billing_interval_days": median_interval,
            "comparison_currency": currency,
        })
        enough_evidence = current is not None and bool(prior)
        completeness_checks = [
            current is not None,
            bool(prior),
            median is not None,
            median_interval is not None,
        ]
        if current is None:
            missing.append("The flagged transaction is no longer present in the transaction database.")
        if not prior:
            missing.append("No earlier same-merchant transaction in the same currency was available.")
        if prior and median_interval is None:
            missing.append("Billing frequency cannot be estimated from the available dates.")

    elif state["detection_type"] == "duplicate":
        candidates = [item for item in flagged if item.get("role") == "possible_duplicate"]
        distinct_ids = {item["transaction_id"] for item in candidates}
        merchant_match = len({item["merchant"].casefold() for item in candidates}) <= 1 and bool(candidates)
        amount_match = (
            len({round(float(item["amount"]), 2) for item in candidates}) <= 1
            and bool(candidates)
        )
        currency_match = len({item.get("currency", "INR").upper() for item in candidates}) <= 1 and bool(candidates)
        dates = [_parse_date(item.get("date")) for item in candidates]
        valid_dates = [value for value in dates if value is not None]
        within_window = (
            len(valid_dates) >= 2
            and (max(valid_dates) - min(valid_dates)).days <= 1
        )
        strong_candidate = (
            len(distinct_ids) >= 2
            and merchant_match
            and amount_match
            and currency_match
            and within_window
        )
        exact_record_fields = (
            len({
                (
                    item["merchant"].casefold(),
                    round(float(item["amount"]), 2),
                    item.get("currency", "INR").upper(),
                    item.get("date"),
                    item.get("category"),
                    item.get("payment_method"),
                )
                for item in candidates
            }) == 1
            and len(candidates) >= 2
        )
        comparison.update({
            "matching_records": len(candidates),
            "distinct_transaction_ids": len(distinct_ids),
            "merchant_matches": merchant_match,
            "amounts_match": amount_match,
            "currencies_match": currency_match,
            "within_one_day": within_window,
            "exact_record_fields_match": exact_record_fields,
            "assessment": (
                "identical_record_fields"
                if exact_record_fields and strong_candidate
                else "strong_duplicate_candidate"
                if strong_candidate
                else "similar_or_insufficient_evidence"
            ),
            "duplicate_likelihood": None,
        })
        enough_evidence = len(distinct_ids) >= 2
        completeness_checks = [
            len(distinct_ids) >= 2,
            merchant_match and amount_match,
            currency_match,
            within_window,
        ]
        if not enough_evidence:
            missing.append("Both distinct transaction records could not be retrieved.")
        if not currency_match:
            missing.append("The matching records have different currencies and should not be treated as equivalent.")
        missing.append("Separate payment-reference and debit-status fields are not stored in Module 3.")
        if enough_evidence and not strong_candidate:
            missing.append("Recorded fields do not establish that the similar entries are duplicate debits.")

    else:
        by_id = {item["transaction_id"]: item for item in evidence}
        ids = [str(value) for value in report.get("related_transaction_ids", []) if value]
        previous = by_id.get(ids[0]) if ids else None
        current = by_id.get(ids[-1]) if len(ids) > 1 else None
        same_currency = (
            previous is not None
            and current is not None
            and previous.get("currency", "INR").upper() == current.get("currency", "INR").upper()
        )
        if current:
            currency = current.get("currency", currency).upper()
        elif previous:
            currency = previous.get("currency", currency).upper()
        if previous is None and report.get("previous_amount") is not None:
            previous_amount = float(report["previous_amount"])
        else:
            previous_amount = float(previous["amount"]) if previous else None
        if current is None and report.get("current_amount") is not None:
            current_amount = float(report["current_amount"])
        else:
            current_amount = float(current["amount"]) if current else None
        amount_difference = (
            round(current_amount - previous_amount, 2)
            if current_amount is not None and previous_amount is not None and same_currency
            else None
        )
        percentage = (
            round((amount_difference / previous_amount) * 100, 2)
            if amount_difference is not None and previous_amount
            else None
        )
        all_subscription = state.get("subscription_evidence", {}).get("transactions", [])
        current_date = _parse_date(current.get("date") if current else report.get("transaction_date"))
        dated_records = [
            item for item in all_subscription
            if item.get("currency", "INR").upper() == currency
        ]
        dated_records = sorted(
            (item for item in dated_records if _parse_date(item.get("date")) is not None),
            key=lambda item: _parse_date(item.get("date")) or date.min,
        )
        intervals = [
            ((_parse_date(right["date"]) or date.min) - (_parse_date(left["date"]) or date.min)).days
            for left, right in zip(dated_records, dated_records[1:])
        ]
        positive_intervals = [value for value in intervals if value > 0]
        median_interval = statistics.median(positive_intervals) if positive_intervals else None
        later_repeats = [
            item for item in dated_records
            if current_date is not None
            and (_parse_date(item["date"]) or date.min) > current_date
            and current_amount is not None
            and item.get("currency", "INR").upper() == currency
            and abs(float(item["amount"]) - current_amount) <= 0.01
        ]
        comparison.update({
            "previous_amount": previous_amount,
            "current_amount": current_amount,
            "previous_date": previous.get("date") if previous else None,
            "current_date": current.get("date") if current else report.get("transaction_date"),
            "absolute_increase": amount_difference,
            "percentage_increase": percentage,
            "historical_payment_count": len(dated_records),
            "median_billing_interval_days": median_interval,
            "same_increased_amount_repeats_after_change": len(later_repeats),
            "mandate_limit": state.get("mandate_evidence", {}).get("limit"),
            "mandate_limit_status": "unavailable",
            "comparison_currency_matches": same_currency,
        })
        enough_evidence = previous is not None and current is not None and same_currency
        completeness_checks = [
            previous is not None,
            current is not None,
            same_currency,
            len(dated_records) >= 2,
            median_interval is not None,
        ]
        if median_interval is None:
            missing.append("Billing frequency cannot be estimated from the available dates.")
        if previous is None or current is None:
            missing.append("Both alert transactions could not be retrieved from the transaction database.")
        elif not same_currency:
            missing.append("The alert transactions have different currencies; no cross-currency increase was calculated.")

    return {
        "investigation_findings": {
            "historical_comparison": comparison,
            "enough_evidence": enough_evidence,
            "evidence_completeness": round(
                sum(completeness_checks) / len(completeness_checks), 2
            ) if completeness_checks else 0.0,
        },
        "missing_information": list(dict.fromkeys(missing)),
        "audit_events": _add_event(state, "compared_evidence_in_python"),
    }


def should_search_external(state: InvestigationState) -> str:
    report = state.get("detection_report", {})
    if (
        state.get("detection_type") == "price_increase"
        and public_provider_name(str(report.get("merchant") or ""))
    ):
        return "search"
    return "generate"


def search_external_pricing(state: InvestigationState) -> Dict[str, Any]:
    report = state["detection_report"]
    currency = str(report.get("metadata", {}).get("currency") or "INR")
    missing = list(state.get("missing_information", []))
    try:
        results = search_provider_pricing(report["merchant"], currency)
    except Exception:
        logger.warning("Public pricing research failed for investigation %s", state["detection_id"])
        results = []
        missing.append("Tavily research was unavailable; the investigation uses internal records only.")
    if not results and os.getenv("TAVILY_API_KEY"):
        missing.append("No relevant public pricing sources were found.")
    elif not os.getenv("TAVILY_API_KEY"):
        missing.append("Tavily is not configured; external pricing research was skipped.")
    return {
        "external_search_evidence": results,
        "missing_information": list(dict.fromkeys(missing)),
        "audit_events": _add_event(
            state,
            f"public_pricing_search:{len(results)}_relevant_results",
        ),
    }


def _build_gemini_model() -> Any:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None
    from langchain_google_genai import ChatGoogleGenerativeAI

    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    kwargs: Dict[str, Any] = {
        "model": model,
        "google_api_key": api_key,
        "timeout": 30,
        "max_retries": 1,
    }
    if not model.startswith("gemini-3"):
        kwargs["temperature"] = 0
    return ChatGoogleGenerativeAI(**kwargs).with_structured_output(InvestigationNarrative)


def _safe_model_context(state: InvestigationState) -> Dict[str, Any]:
    """Keep transaction details local unless an operator explicitly opts in."""
    findings = state["investigation_findings"]
    comparison = findings["historical_comparison"]
    context = {
        "detection_type": state["detection_type"],
        "supporting_history_available": comparison.get("historical_transaction_count", 0) > 0
        or comparison.get("historical_payment_count", 0) > 1
        or comparison.get("matching_records", 0) > 1,
        "comparison_is_consistent": comparison.get("assessment") in {
            "strong_duplicate_candidate",
            "identical_record_fields",
        },
        "billing_interval_estimated": comparison.get("median_billing_interval_days") is not None,
        "mandate_information_available": bool(state.get("mandate_evidence", {}).get("available")),
        "public_sources_available": bool(state.get("external_search_evidence")),
        "evidence_gaps_present": bool(state.get("missing_information")),
        "enough_evidence_for_assessment": findings.get("enough_evidence", False),
    }
    if os.getenv("GEMINI_SHARE_TRANSACTION_DATA", "").strip().lower() in {"1", "true", "yes"}:
        context["transaction_context"] = {
            "merchant": state["detection_report"]["merchant"],
            "transactions": [
                {
                    "role": item["role"],
                    "amount": item["amount"],
                    "currency": item["currency"],
                    "date": item["date"],
                    "category": item.get("category"),
                }
                for item in state.get("transaction_evidence", [])
            ],
            "comparison": comparison,
            "public_pricing_sources": [
                {
                    "title": item["title"],
                    "url": item["url"],
                    "excerpt": item["excerpt"],
                    "official": item["official"],
                }
                for item in state.get("external_search_evidence", [])
            ],
        }
    return context


def generate_report(state: InvestigationState) -> Dict[str, Any]:
    model = None
    narrative: Optional[InvestigationNarrative] = None
    missing = list(state.get("missing_information", []))
    explanation_mode = "evidence_only"
    if (
        state.get("detection_type") == "price_increase"
        and not public_provider_name(str(state["detection_report"].get("merchant") or ""))
    ):
        missing.append("The merchant is not a recognized public provider; external pricing research was skipped.")
    try:
        model = _build_gemini_model()
        if model is not None:
            narrative = model.invoke([
                ("system", SYSTEM_PROMPT),
                ("human", json.dumps(_safe_model_context(state))),
            ])
            if not isinstance(narrative, InvestigationNarrative):
                narrative = InvestigationNarrative.model_validate(narrative)
            explanation_mode = "gemini"
    except Exception:
        logger.warning("Gemini narrative generation failed for detection %s", state["detection_id"])
        missing.append("Gemini was unavailable; an explicitly marked evidence-only summary is shown.")

    if narrative is None:
        missing.append("No Gemini-generated explanation is included.")
        narrative = _evidence_only_narrative(state)

    report = state["detection_report"]
    findings = state["investigation_findings"]
    external = state.get("external_search_evidence", [])
    evidence = state.get("transaction_evidence", [])
    mandate = state.get("mandate_evidence", {"available": False})
    sources = [
        {
            "title": item["title"],
            "url": item["url"],
            "official": item["official"],
            "source_type": "public_web",
        }
        for item in external
    ]
    final_report = {
        "investigation_id": "",
        "detection_type": state["detection_type"],
        "merchant": report["merchant"],
        "investigation_status": (
            "completed" if findings["enough_evidence"] else "insufficient_evidence"
        ),
        "original_detection": report,
        "evidence": evidence,
        "subscription_findings": {
            "recorded_subscription_available": bool(
                state.get("subscription_evidence", {}).get("recorded_subscription_available")
            ),
            "source": state.get("subscription_evidence", {}).get("source"),
            "historical_payment_count": findings["historical_comparison"].get(
                "historical_payment_count",
                findings["historical_comparison"].get("historical_transaction_count", 0),
            ),
            "median_billing_interval_days": findings["historical_comparison"].get(
                "median_billing_interval_days"
            ),
        },
        "historical_comparison": findings["historical_comparison"],
        "mandate_findings": mandate,
        "related_alerts": state.get("related_alerts", []),
        "external_research": external,
        "investigation_summary": narrative.investigation_summary,
        "possible_explanation": narrative.possible_explanation,
        "confidence": None,
        "evidence_completeness": findings["evidence_completeness"],
        "missing_information": list(dict.fromkeys(missing)),
        "recommended_actions": narrative.recommended_actions,
        "sources": sources,
        "explanation_mode": explanation_mode,
        "created_at": datetime.now(timezone.utc),
    }
    return {
        "final_investigation_report": final_report,
        "missing_information": final_report["missing_information"],
        "audit_events": _add_event(state, f"generated_report:{explanation_mode}"),
    }


def _evidence_only_narrative(state: InvestigationState) -> InvestigationNarrative:
    findings = state["investigation_findings"]
    comparison = findings["historical_comparison"]
    missing = state.get("missing_information", [])
    if state["detection_type"] == "price_increase":
        summary = (
            "Evidence-only summary: the stored alert and available merchant payment history "
            "were compared. The records do not establish why the amount changed."
        )
        explanation = (
            "A plan change, billing adjustment, or other charge difference is possible, "
            "but the available records cannot confirm the cause or that a provider changed its price."
        )
        actions = [
            "Compare the charge with the provider's account billing history.",
            "Check any plan-change or billing notices before changing the mandate.",
        ]
    elif state["detection_type"] == "duplicate":
        assessment = comparison.get("assessment", "similar_or_insufficient_evidence")
        summary = (
            "Evidence-only summary: the retrieved transaction records were compared by "
            f"merchant, amount, currency, date, and transaction ID. Assessment: {assessment}."
        )
        explanation = (
            "Similar records can represent separate legitimate purchases. The stored data alone "
            "does not confirm that two debits occurred."
        )
        actions = [
            "Check the bank or payment-provider statement for both transaction references.",
            "Contact the provider if both entries appear as completed debits.",
        ]
    else:
        summary = (
            "Evidence-only summary: the flagged transaction was compared with earlier "
            "same-merchant records where available."
        )
        explanation = (
            "The alert indicates an unusual recorded pattern, not confirmed fraud. "
            "Available transaction history may not explain the reason for the difference."
        )
        actions = [
            "Verify that you recognize the transaction with your payment provider.",
            "Review the merchant's billing history for a matching charge.",
        ]

    if not findings.get("enough_evidence") or missing:
        summary += " Some supporting information is unavailable."
    return InvestigationNarrative(
        investigation_summary=summary,
        possible_explanation=explanation,
        recommended_actions=actions,
    )


def validate_report(state: InvestigationState) -> Dict[str, Any]:
    from schemas import InvestigationOut

    report = state.get("final_investigation_report")
    if not report:
        raise ValueError("Investigation report generation did not produce a result.")
    validated = InvestigationOut.model_validate(report)
    return {
        "final_investigation_report": validated.model_dump(mode="json"),
        "audit_events": _add_event(state, "validated_report"),
    }
