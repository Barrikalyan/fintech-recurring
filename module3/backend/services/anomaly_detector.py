"""
Feature 3: AI-based anomaly detection using Scikit-learn Isolation Forest
with log preprocessing and safe rule-based fallback for small/uniform datasets.
"""

from collections import Counter, defaultdict
import math
import re
from typing import Any, Dict, List
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from config import (
    ANOMALY_MIN_SAMPLES_ML,
    CURRENCY_SYMBOLS,
    DEFAULT_CURRENCY,
    SEVERITY_THRESHOLDS,
)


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


def compute_anomaly_severity(
    risk_score: float,
    ratio_to_median: float,
    thresholds: Dict[str, float] | None = None,
) -> str:
    """Classify severity of a potential anomaly using configurable thresholds."""
    cfg = thresholds or SEVERITY_THRESHOLDS["anomaly"]
    effective_ratio = max(ratio_to_median, (1.0 / ratio_to_median) if ratio_to_median > 0 else 1.0)
    if risk_score >= cfg["high_score"] or effective_ratio >= cfg["high_ratio"]:
        return "High"
    if risk_score >= cfg["medium_score"] or effective_ratio >= cfg["medium_ratio"]:
        return "Medium"
    return "Low"


def detect_anomalies(
    transactions: List[Dict[str, Any]],
    thresholds: Dict[str, float] | None = None,
) -> List[Dict[str, Any]]:
    """
    Detect unusual transaction amounts using log-transformed Isolation Forest when
    sufficient data is present, and rule-based MAD/median fallback on small datasets.
    Important: Never declares confirmed fraud; labels findings as potential anomalies
    requiring user review.
    """
    valid_txns = []
    for transaction in transactions:
        merchant = str(transaction.get("merchant") or "").strip()
        date = str(transaction.get("date") or "").strip()
        amount = _safe_positive_amount(transaction.get("amount"))
        if merchant and date and amount is not None:
            normalized = dict(transaction)
            normalized["merchant"] = merchant
            normalized["amount"] = amount
            normalized["date"] = date
            valid_txns.append(normalized)
    n = len(valid_txns)
    if n < 3:
        # Insufficient data to establish a baseline pattern safely
        return []

    amounts = np.array([float(t["amount"]) for t in valid_txns], dtype=float)
    if np.ptp(amounts) <= 1e-9:
        # All transaction amounts are identical; no amount anomaly exists
        return []

    median_amount = float(np.median(amounts))
    log_amounts = np.log1p(amounts)
    median_log = float(np.median(log_amounts))
    mad_log = float(np.median(np.abs(log_amounts - median_log)))

    merchant_counts = Counter(str(t["merchant"]) for t in valid_txns)
    merchant_amounts: Dict[str, List[float]] = defaultdict(list)
    for t in valid_txns:
        merchant_amounts[str(t["merchant"])].append(float(t["amount"]))
    merchant_medians = {m: float(np.median(vals)) for m, vals in merchant_amounts.items()}

    use_ml = n >= ANOMALY_MIN_SAMPLES_ML
    ml_preds = np.ones(n, dtype=int)
    ml_risk_scores = np.zeros(n, dtype=float)

    if use_ml:
        merchant_rarity = np.array([1.0 / merchant_counts[str(t["merchant"])] for t in valid_txns], dtype=float)
        features = np.column_stack([log_amounts, merchant_rarity])
        scaler = StandardScaler()
        scaled_features = scaler.fit_transform(features)
        try:
            model = IsolationForest(
                n_estimators=150,
                contamination="auto",
                random_state=42,
            )
            model.fit(scaled_features)
            ml_preds = model.predict(scaled_features)
            raw_scores = model.decision_function(scaled_features)
            ml_risk_scores = np.clip(0.5 - raw_scores * 1.6, 0.05, 0.99)
        except (ValueError, RuntimeError, FloatingPointError):
            use_ml = False
            ml_preds = np.ones(n, dtype=int)

    alerts: List[Dict[str, Any]] = []

    for idx, tx in enumerate(valid_txns):
        amount = float(tx["amount"])
        merchant = str(tx["merchant"])
        currency = tx.get("currency") or DEFAULT_CURRENCY
        ratio_global = amount / median_amount if median_amount > 0 else 1.0
        m_median = merchant_medians[merchant]
        ratio_merchant = amount / m_median if m_median > 0 else 1.0

        mod_z = (
            0.6745 * (float(log_amounts[idx]) - median_log) / mad_log
            if mad_log > 1e-9
            else 0.0
        )

        is_recurring_merchant = merchant_counts[merchant] >= 3
        is_consistent_with_merchant = is_recurring_merchant and (0.5 <= ratio_merchant <= 1.8)

        is_statistically_unusual_high = (ratio_global >= 2.2 or mod_z >= 2.5) and not is_consistent_with_merchant
        is_statistically_unusual_low = (ratio_global <= 0.2 or mod_z <= -2.8) and not is_consistent_with_merchant
        is_merchant_spike = merchant_counts[merchant] >= 2 and (ratio_merchant >= 2.0 or ratio_merchant <= 0.25)

        if use_ml:
            flagged = (ml_preds[idx] == -1) and (
                is_statistically_unusual_high or is_statistically_unusual_low or is_merchant_spike
            )
            # Also catch extreme spikes for unfamiliar/non-recurring merchants or merchant spikes
            if not flagged and not is_consistent_with_merchant and (ratio_global >= 4.0 or mod_z >= 3.5):
                flagged = True
            if not flagged and is_merchant_spike and ratio_merchant >= 3.0:
                flagged = True
            risk_score = round(float(max(ml_risk_scores[idx], min(0.98, 0.35 + abs(mod_z) * 0.12))), 3)
            detection_method = "isolation_forest"
        else:
            flagged = (
                (not is_consistent_with_merchant and ((ratio_global >= 2.5) or (ratio_global <= 0.2) or (abs(mod_z) >= 3.0)))
                or is_merchant_spike
            )
            magnitude = max(abs(mod_z) / 5.0, min(1.0, max(ratio_global, 1.0 / max(ratio_global, 1e-6)) / 6.0))
            risk_score = round(float(np.clip(0.35 + magnitude * 0.6, 0.35, 0.98)), 3)
            detection_method = "rule_based_fallback"

        if not flagged:
            continue

        severity = compute_anomaly_severity(
            risk_score=risk_score,
            ratio_to_median=ratio_global,
            thresholds=thresholds,
        )

        amount_str = _format_amount(amount, currency)
        typical_str = _format_amount(round(median_amount, 2), currency)

        if amount > median_amount:
            direction_text = (
                f"significantly higher than your typical recurring payment amount (around {typical_str})"
            )
        else:
            direction_text = (
                f"unusually low compared to your typical recurring payment amount (around {typical_str})"
            )

        familiarity_note = (
            f"{merchant} also appears only once in your transaction history. "
            if merchant_counts[merchant] == 1
            else ""
        )

        reason = (
            f"A charge of {amount_str} from {merchant} on {tx['date']} is {direction_text}. "
            f"{familiarity_note}"
            f"This is flagged for review as a potential anomaly and does not confirm fraud."
        )
        suggested_action = (
            f"Verify that you recognize this {amount_str} payment to {merchant}. "
            f"If you did not authorize it, contact your bank or payment provider to review the transaction."
        )

        alerts.append({
            "merchant": merchant,
            "category": "Potential Anomaly",
            "previous_amount": round(median_amount, 2),
            "current_amount": round(amount, 2),
            "increase_amount": round(amount - median_amount, 2),
            "percentage_change": round(((amount - median_amount) / median_amount) * 100.0, 2) if median_amount > 0 else None,
            "transaction_date": str(tx["date"]),
            "severity": severity,
            "reason": reason,
            "suggested_action": suggested_action,
            "related_transaction_ids": [str(tx.get("transaction_id", ""))],
            "anomaly_score": risk_score,
            "metadata": {
                "detection_method": detection_method,
                "typical_median_amount": round(median_amount, 2),
                "ratio_to_median": round(ratio_global, 2),
                "merchant_occurrence_count": merchant_counts[merchant],
                "currency": currency,
            },
        })

    return alerts
