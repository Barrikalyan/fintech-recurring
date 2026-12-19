"""
Feature 1: Subscription price increase detection service.
"""

from collections import defaultdict
from datetime import date
import math
import re
from typing import Any, Dict, List

from config import CURRENCY_SYMBOLS, DEFAULT_CURRENCY, SEVERITY_THRESHOLDS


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
    return amount


def _is_obvious_non_recurring(record: Dict[str, Any]) -> bool:
    text = " ".join(
        str(record.get(field) or "")
        for field in ("category", "description")
    ).lower()
    return any(
        marker in text
        for marker in ("tax", "fee", "one-time", "one time", "purchase", "refund")
    )


RECOGNIZED_SUBSCRIPTION_PROVIDERS = {
    "netflix",
    "spotify",
    "apple icloud",
    "amazon prime",
    "prime video",
    "google storage",
    "google one",
    "youtube premium",
    "disney+ hotstar",
    "disney hotstar",
    "hotstar",
    "jiofiber",
    "jio fiber",
    "airtel broadband",
    "chatgpt plus",
    "openai",
    "swiggy one",
    "zomato gold",
}

ORDINARY_PURCHASE_MARKERS = (
    "grocery", "groceries", "fuel", "gas station", "petrol", "diesel",
    "cafe", "coffee", "restaurant", "lunch", "dinner", "breakfast",
    "food", "shopping", "retail", "pharmacy", "medicine",
)

SUBSCRIPTION_CATEGORY_MARKERS = (
    "subscription", "streaming", "entertainment", "cloud",
    "saas", "software", "telecom", "broadband", "internet",
    "mobile plan", "digital", "e-mandate",
)

SUBSCRIPTION_DESCRIPTION_MARKERS = (
    "monthly subscription", "annual subscription", "recurring",
    "subscription", "membership", "plan", "e-mandate",
)


def _merchant_key(merchant: str) -> str:
    return re.sub(r"\s+", " ", merchant.strip().lower())


def _record_text(record: Dict[str, Any]) -> str:
    return " ".join(
        str(record.get(field) or "")
        for field in ("merchant", "category", "description")
    ).lower()


def _is_obvious_ordinary_purchase(record: Dict[str, Any]) -> bool:
    text = _record_text(record)
    return any(marker in text for marker in ORDINARY_PURCHASE_MARKERS)


def _is_recognized_subscription_provider(merchant: str) -> bool:
    key = _merchant_key(merchant)
    if key in RECOGNIZED_SUBSCRIPTION_PROVIDERS:
        return True
    return any(
        key.startswith(f"{provider} ")
        or key.endswith(f" {provider}")
        for provider in RECOGNIZED_SUBSCRIPTION_PROVIDERS
    )


def _has_subscription_record_evidence(record: Dict[str, Any]) -> bool:
    category = str(record.get("category") or "").lower()
    description = str(record.get("description") or "").lower()
    category_match = any(marker in category for marker in SUBSCRIPTION_CATEGORY_MARKERS)
    description_match = any(marker in description for marker in SUBSCRIPTION_DESCRIPTION_MARKERS)
    return category_match or description_match


def _parse_iso_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value[:10])
    except (TypeError, ValueError):
        return None


def _has_consistent_recurring_interval(records: List[Dict[str, Any]]) -> bool:
    dates = sorted(
        parsed
        for parsed in (_parse_iso_date(str(record.get("date") or "")) for record in records)
        if parsed is not None
    )
    if len(dates) < 2:
        return False

    intervals = [
        (later - earlier).days
        for earlier, later in zip(dates, dates[1:])
        if later > earlier
    ]
    if not intervals:
        return False

    median_interval = sorted(intervals)[len(intervals) // 2]
    return 20 <= median_interval <= 70 or 335 <= median_interval <= 400


def _is_subscription_merchant(merchant: str, records: List[Dict[str, Any]]) -> bool:
    if len(records) < 2:
        return False
    if any(_is_obvious_ordinary_purchase(record) for record in records):
        return False
    if not _has_consistent_recurring_interval(records):
        return False

    if _is_recognized_subscription_provider(merchant):
        return True

    evidence_count = sum(
        1 for record in records
        if _has_subscription_record_evidence(record)
    )
    return evidence_count >= 2


def compute_price_increase_severity(
    percentage_change: float,
    increase_amount: float,
    thresholds: Dict[str, float] | None = None,
) -> str:
    """Classify severity of a price increase using configurable thresholds."""
    cfg = thresholds or SEVERITY_THRESHOLDS["price_increase"]
    if percentage_change >= cfg["high_pct"] or increase_amount >= cfg["high_amount"]:
        return "High"
    if percentage_change >= cfg["medium_pct"] or increase_amount >= cfg["medium_amount"]:
        return "Medium"
    return "Low"


def detect_price_increases(
    transactions: List[Dict[str, Any]],
    thresholds: Dict[str, float] | None = None,
) -> List[Dict[str, Any]]:
    """
    Group transactions by merchant, identify recurring subscriptions (>= 2 records),
    and compare consecutive billing amounts chronologically.
    Price decreases or equal amounts do NOT trigger alerts.
    Multiple price increases over time are each recorded.
    """
    if not transactions:
        return []

    by_merchant: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for tx in transactions:
        merchant = str(tx.get("merchant") or "").strip()
        amount = _safe_positive_amount(tx.get("amount"))
        date = str(tx.get("date") or "").strip()
        if not merchant or amount is None or not date:
            continue
        if _is_obvious_non_recurring(tx):
            continue
        normalized = dict(tx)
        normalized["amount"] = amount
        by_merchant[merchant].append(normalized)

    alerts: List[Dict[str, Any]] = []

    for merchant, records in sorted(by_merchant.items()):
        if len(records) < 2:
            continue
        if not _is_subscription_merchant(merchant, records):
            continue

        # Sort chronologically by date, then transaction_id for deterministic ordering
        sorted_records = sorted(
            records,
            key=lambda r: (str(r["date"]), str(r.get("transaction_id", ""))),
        )

        for idx in range(1, len(sorted_records)):
            prev = sorted_records[idx - 1]
            curr = sorted_records[idx]

            old_amount = _safe_positive_amount(prev["amount"])
            new_amount = _safe_positive_amount(curr["amount"])
            if old_amount is None or new_amount is None:
                continue

            # Guard against missing/non-positive previous amounts or price decreases
            if old_amount <= 0 or new_amount <= old_amount + 1e-6:
                continue

            increase_amount = round(new_amount - old_amount, 2)
            percentage_change = round(((new_amount - old_amount) / old_amount) * 100.0, 2)
            currency = curr.get("currency") or prev.get("currency") or DEFAULT_CURRENCY
            severity = compute_price_increase_severity(
                percentage_change=percentage_change,
                increase_amount=increase_amount,
                thresholds=thresholds,
            )

            old_str = _format_amount(old_amount, currency)
            new_str = _format_amount(new_amount, currency)
            diff_str = _format_amount(increase_amount, currency)

            reason = (
                f"Your {merchant} subscription increased from {old_str} to {new_str}. "
                f"This is a {percentage_change:.2f}% increase (+{diff_str}) "
                f"compared to your charge on {prev['date']}. "
                f"Please review the updated subscription price."
            )
            suggested_action = (
                f"Confirm whether you upgraded your {merchant} plan or received a tariff revision notice. "
                f"If unexpected, review or manage your e-mandate and subscription settings."
            )

            alerts.append({
                "merchant": merchant,
                "category": "Price Increase",
                "previous_amount": round(old_amount, 2),
                "current_amount": round(new_amount, 2),
                "increase_amount": increase_amount,
                "percentage_change": percentage_change,
                "transaction_date": str(curr["date"]),
                "severity": severity,
                "reason": reason,
                "suggested_action": suggested_action,
                "related_transaction_ids": [
                    str(prev.get("transaction_id", "")),
                    str(curr.get("transaction_id", "")),
                ],
                "anomaly_score": None,
                "metadata": {
                    "previous_date": str(prev["date"]),
                    "currency": currency,
                },
            })

    return alerts
