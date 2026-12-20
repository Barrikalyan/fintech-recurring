"""Basic Mandate Monitoring service (Option A: honest payment-rail signals, no DB migration).

Standard Indian CSV/XLSX bank statements do not expose NPCI/bank mandate IDs (UMRN),
maximum limits, or expiry dates. This module strictly inspects transaction narrations
for payment-rail hints and keeps mandate_registry_connected=False so downstream agents
(such as the Module 9 Multi-Agent Orchestrator) never fabricate limit or validity checks.
"""

from collections import Counter
import re
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.services.subscription_service import run_user_subscription_detection
from app.services.transaction_service import get_user_transactions

_AUTOPAY_RAIL_PATTERNS: tuple[tuple[str, str], ...] = (
    ("E-MANDATE", r"\bE[- ]?MANDATE\b"),
    ("AUTOPAY", r"\bAUTO[- ]?PAY\b"),
    ("NACH", r"\bNACH\b"),
    ("ACH", r"\bACH\s*D[-/\s]|\bACH/"),
    ("ECS", r"\bECS\b"),
    ("STANDING INSTRUCTION", r"\bSI\b[-/\s]|\bSTANDING\s+INSTRUCTION\b"),
)

_MANDATE_DISCLAIMER = (
    "No live NPCI or bank mandate registry is connected. "
    "Payment-rail signals are inferred strictly from bank statement narrations; "
    "mandate limits, status, and expiry dates cannot be verified from statements alone."
)


def detect_payment_rail(description: str) -> dict[str, Any]:
    """Classify the payment rail hint inside a raw bank statement narration."""
    text = (description or "").strip().upper()
    if not text:
        return {
            "rail_detected": "UNKNOWN",
            "autopay_signal": False,
            "autopay_confirmed": False,
            "note": "Empty narration; no payment-rail signal available.",
        }

    for label, pattern in _AUTOPAY_RAIL_PATTERNS:
        if re.search(pattern, text):
            return {
                "rail_detected": label,
                "autopay_signal": True,
                "autopay_confirmed": False,
                "note": (
                    f"Possible autopay rail signal ({label}) detected in narration. "
                    "Active mandate status and limit cannot be confirmed without a bank/NPCI registry."
                ),
            }

    if re.search(r"\bUPI(?:/DR|/CR|[-/\s]|$)", text) or "@" in text:
        return {
            "rail_detected": "UPI/DR",
            "autopay_signal": False,
            "autopay_confirmed": False,
            "note": (
                "UPI debit rail detected. Standard bank statements do not distinguish "
                "one-time UPI payments from UPI AutoPay debits."
            ),
        }

    if re.search(r"\b(POS|ECOM|CARD)\b", text) or re.search(r"\*[A-Z]{2,}", text):
        return {
            "rail_detected": "CARD / MERCHANT",
            "autopay_signal": False,
            "autopay_confirmed": False,
            "note": (
                "Card/merchant descriptor detected without an explicit mandate marker. "
                "Recurring behavior is inferred from transaction history."
            ),
        }

    if re.search(r"\b(IMPS|NEFT|RTGS)\b", text):
        match = re.search(r"\b(IMPS|NEFT|RTGS)\b", text)
        rail = match.group(1) if match else "BANK TRANSFER"
        return {
            "rail_detected": rail,
            "autopay_signal": False,
            "autopay_confirmed": False,
            "note": f"{rail} bank transfer detected; no explicit mandate marker present.",
        }

    return {
        "rail_detected": "OTHER",
        "autopay_signal": False,
        "autopay_confirmed": False,
        "note": "No explicit mandate indicator found in narration.",
    }


def _summarize_rails(merchant: str, matched_txns: list[Any]) -> dict[str, Any]:
    if not matched_txns:
        return {
            "merchant": merchant,
            "transactions_checked": 0,
            "rail_detected": "UNKNOWN",
            "rails_seen": [],
            "autopay_signal": False,
            "autopay_confirmed": False,
            "mandate_registry_connected": False,
            "limit_check_available": False,
            "note": "No matching debit transactions found to inspect for mandate signals.",
        }

    rail_counts: Counter[str] = Counter()
    any_autopay_signal = False
    sample_note = ""

    for tx in matched_txns:
        info = detect_payment_rail(tx.description or "")
        rail = info["rail_detected"]
        rail_counts[rail] += 1
        if info["autopay_signal"]:
            any_autopay_signal = True
            sample_note = info["note"]
        elif not sample_note:
            sample_note = info["note"]

    primary_rail = rail_counts.most_common(1)[0][0]
    rails_seen = [{"rail": rail, "count": count} for rail, count in rail_counts.most_common()]

    return {
        "merchant": merchant,
        "transactions_checked": len(matched_txns),
        "rail_detected": primary_rail,
        "rails_seen": rails_seen,
        "autopay_signal": any_autopay_signal,
        "autopay_confirmed": False,
        "mandate_registry_connected": False,
        "limit_check_available": False,
        "note": sample_note,
    }


def assess_merchant_mandate(
    db: Session,
    user_id: UUID,
    merchant: str,
    upload_id: UUID | None = None,
) -> dict[str, Any]:
    """Inspect payment-rail mandate signals for a single merchant scoped to current user."""
    target = (merchant or "").strip()
    target_lower = target.lower()
    txns = get_user_transactions(db, user_id=user_id)
    if upload_id is not None:
        txns = [tx for tx in txns if tx.upload_id == upload_id]
    matched = [
        tx
        for tx in txns
        if tx.transaction_type == "DEBIT"
        and (
            (tx.merchant_name or "").strip().lower() == target_lower
            or (target_lower and target_lower in (tx.merchant_name or tx.description or "").lower())
        )
    ]
    result = _summarize_rails(target, matched)
    result["disclaimer"] = _MANDATE_DISCLAIMER
    return result


def list_user_mandate_signals(
    db: Session,
    user_id: UUID,
    upload_id: UUID | None = None,
) -> dict[str, Any]:
    """Summarize mandate rail signals across all detected recurring merchants for a user."""
    txns = get_user_transactions(db, user_id=user_id)
    if upload_id is not None:
        txns = [tx for tx in txns if tx.upload_id == upload_id]
    debits = [tx for tx in txns if tx.transaction_type == "DEBIT"]
    sub_report = run_user_subscription_detection(db, user_id=user_id, upload_id=upload_id)
    subscriptions = list(sub_report.get("subscriptions") or [])

    items: list[dict[str, Any]] = []
    autopay_signal_count = 0

    for sub in subscriptions:
        merchant_name = str(sub.get("merchant") or sub.get("merchant_name") or "").strip()
        if not merchant_name:
            continue
        m_lower = merchant_name.lower()
        base_lower = m_lower.split(" (", 1)[0].strip()
        matched = [
            tx
            for tx in debits
            if (tx.merchant_name or "").strip().lower() in (m_lower, base_lower)
            or base_lower in (tx.merchant_name or tx.description or "").lower()
        ]
        summary = _summarize_rails(merchant_name, matched)
        summary["frequency"] = sub.get("frequency")
        summary["latest_amount"] = str(sub.get("latest_amount")) if sub.get("latest_amount") is not None else None
        if summary["autopay_signal"]:
            autopay_signal_count += 1
        items.append(summary)

    return {
        "mandate_registry_connected": False,
        "limit_check_available": False,
        "total_recurring_checked": len(items),
        "autopay_signal_count": autopay_signal_count,
        "items": items,
        "disclaimer": _MANDATE_DISCLAIMER,
    }
