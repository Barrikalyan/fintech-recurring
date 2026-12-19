"""
Feature 2: Possible duplicate payment detection service.
"""

from collections import defaultdict
from datetime import date, timedelta
import math
import re
from typing import Any, Dict, List, Tuple
 
from config import CURRENCY_SYMBOLS, DEFAULT_CURRENCY, DUPLICATE_WINDOW_DAYS, SEVERITY_THRESHOLDS


def _format_amount(amount: float, currency: str = DEFAULT_CURRENCY) -> str:
    symbol = CURRENCY_SYMBOLS.get(currency, f"{currency} ")
    if float(amount).is_integer():
        return f"{symbol}{int(amount):,}"
    return f"{symbol}{amount:,.2f}"


def _safe_positive_amount(value: Any) -> float | None:
    if value is None:
        return None
    try:
        text = re.sub(r"(?:₹|INR|Rs\.?|,|\s)", "", str(value), flags=re.IGNORECASE)
        amount = float(text)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(amount) or amount <= 0:
        return None
    return round(amount, 2)


def _parse_iso_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value).strip())
    except (TypeError, ValueError):
        return None


def compute_duplicate_severity(
    match_count: int,
    amount: float,
    thresholds: Dict[str, float] | None = None,
) -> str:
    """Classify severity of a possible duplicate payment."""
    cfg = thresholds or SEVERITY_THRESHOLDS["duplicate_payment"]
    if match_count >= cfg["high_count"] or amount >= cfg["high_amount"]:
        return "High"
    if amount >= cfg["medium_amount"]:
        return "Medium"
    return "Low"


def detect_duplicate_payments(
    transactions: List[Dict[str, Any]],
    thresholds: Dict[str, float] | None = None,
    window_days: int = DUPLICATE_WINDOW_DAYS,
) -> List[Dict[str, Any]]:
    """
    Identify transactions sharing the same cleaned merchant, amount, and date.
    Never labels duplicates as confirmed fraud; flags them as possible duplicates for review.
    """
    if not transactions:
        return []

    # The same transaction ID is an import identity, not an independent payment.
    unique_by_id: Dict[str, Dict[str, Any]] = {}
    for tx in transactions:
        merchant = str(tx.get("merchant") or "").strip()
        amount = _safe_positive_amount(tx.get("amount"))
        iso_date = _parse_iso_date(tx.get("date"))
        tx_id = str(tx.get("transaction_id") or "").strip()
        if not merchant or amount is None or iso_date is None:
            continue
        normalized = dict(tx)
        normalized["merchant"] = merchant
        normalized["amount"] = amount
        normalized["date"] = iso_date.isoformat()
        if tx_id:
            unique_by_id.setdefault(tx_id, normalized)

        if not tx_id:
            fallback_key = f"NO-ID-{len(unique_by_id)}"
            unique_by_id[fallback_key] = normalized

    groups: Dict[Tuple[str, float], List[Dict[str, Any]]] = defaultdict(list)
    for tx in unique_by_id.values():
        key = (str(tx["merchant"]), round(float(tx["amount"]), 2))
        groups[key].append(tx)

    alerts: List[Dict[str, Any]] = []

    window = max(0, int(window_days))
    for (merchant, amount), matched in sorted(groups.items(), key=lambda x: (x[0][0], x[0][1])):
        ordered = sorted(matched, key=lambda tx: (tx["date"], str(tx.get("transaction_id", ""))))
        clusters: List[List[Dict[str, Any]]] = []
        for tx in ordered:
            tx_date = _parse_iso_date(tx["date"])
            placed = False
            for cluster in clusters:
                cluster_start = min(_parse_iso_date(item["date"]) for item in cluster)
                cluster_end = max(_parse_iso_date(item["date"]) for item in cluster)
                if (
                    tx_date is not None
                    and cluster_start is not None
                    and cluster_end is not None
                    and tx_date - cluster_end <= timedelta(days=window)
                    and cluster_start - tx_date <= timedelta(days=window)
                ):
                    cluster.append(tx)
                    placed = True
                    break
            if not placed:
                clusters.append([tx])

        for cluster in clusters:
            if len(cluster) < 2:
                continue

            tx_ids = sorted(
                str(t.get("transaction_id", ""))
                for t in cluster
                if str(t.get("transaction_id", "")).strip()
            )
            if len(set(tx_ids)) < 2:
                continue

            dates = sorted(str(t["date"]) for t in cluster)
            date = dates[0]
            match_count = len(set(tx_ids))
            currency = cluster[0].get("currency") or DEFAULT_CURRENCY
            severity = compute_duplicate_severity(match_count, amount, thresholds=thresholds)
            amount_str = _format_amount(amount, currency)
            ids_display = ", ".join(tx_ids)

            reason = (
                f"Found {match_count} matching payments of {amount_str} to {merchant} within {window} day(s) "
                f"(Transaction IDs: {ids_display}; dates: {', '.join(dates)}). This could be an accidental "
                f"duplicate charge and requires verification rather than being confirmed as fraud."
            )
            suggested_action = (
                f"Check your bank or UPI statement for {dates[0]} to verify whether {merchant} billed you "
                f"multiple times, and raise a refund or dispute request if one charge was unintended."
            )

            alerts.append({
                "merchant": merchant,
                "category": "Possible Duplicate",
                "previous_amount": amount,
                "current_amount": amount,
                "increase_amount": None,
                "percentage_change": None,
                "transaction_date": date,
                "severity": severity,
                "reason": reason,
                "suggested_action": suggested_action,
                "related_transaction_ids": tx_ids,
                "anomaly_score": None,
                "metadata": {
                    "matching_count": match_count,
                    "window_days": window,
                    "currency": currency,
                },
            })

    return alerts
