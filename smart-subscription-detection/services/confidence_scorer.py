"""Explainable rule-based heuristic confidence scorer (0-100).

Explicitly framed as a deterministic heuristic score rather than a
statistically calibrated probability. Combines five transparent signals:
1. Transaction count (max 25)
2. Merchant matching quality (max 20)
3. Payment interval consistency (max 25)
4. Amount consistency (max 15)
5. Historical pattern strength (max 15)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


SCORING_METHOD = "rule_based_heuristic"
SCORING_DISCLAIMER = (
    "This confidence score (0-100) is a deterministic rule-based heuristic reflecting "
    "pattern strength across transaction count, merchant match quality, interval consistency, "
    "amount consistency, and history span. It is NOT a statistically calibrated probability."
)


@dataclass(frozen=True)
class ConfidenceResult:
    """Explainable heuristic score breakdown for a merchant group."""

    confidence_score: float  # Strictly bounded 0.0 - 100.0
    classification: str
    score_breakdown: Dict[str, float]
    supporting_evidence: List[str] = field(default_factory=list)
    uncertainty_reasons: List[str] = field(default_factory=list)
    scoring_method: str = SCORING_METHOD
    scoring_disclaimer: str = SCORING_DISCLAIMER

    def to_dict(self) -> dict:
        return {
            "confidence_score": self.confidence_score,
            "classification": self.classification,
            "score_breakdown": self.score_breakdown,
            "supporting_evidence": self.supporting_evidence,
            "uncertainty_reasons": self.uncertainty_reasons,
            "scoring_method": self.scoring_method,
            "scoring_disclaimer": self.scoring_disclaimer,
        }


class ConfidenceScorer:
    """Computes transparent 0-100 heuristic scores for recurring payment candidates."""

    def score(
        self,
        *,
        transaction_count: int,
        frequency: str,
        classification: str,
        interval_consistency_ratio: float,
        avg_interval_deviation_days: float | None,
        merchant_confidence: float,
        merchant_match_method: str,
        is_known_merchant: bool,
        price_status: str,
        history_span_days: int,
        has_same_day_multiple: bool = False,
    ) -> ConfidenceResult:
        evidence: List[str] = []
        uncertainties: List[str] = []

        # 1. Transaction count (max 25 pts)
        if transaction_count <= 1:
            count_pts = 5.0
            uncertainties.append("Only 1 transaction is available; cannot confirm recurrence.")
        elif transaction_count == 2:
            count_pts = 14.0
            evidence.append("2 transactions recorded for this merchant.")
            uncertainties.append("Only 2 transactions exist; a third cycle will strengthen confirmation.")
        elif transaction_count == 3:
            count_pts = 20.0
            evidence.append("3 transactions recorded, meeting strong recurring threshold.")
        elif transaction_count in (4, 5):
            count_pts = 23.0
            evidence.append(f"{transaction_count} transactions recorded across multiple cycles.")
        else:
            count_pts = 25.0
            evidence.append(f"{transaction_count} transactions recorded, demonstrating sustained history.")

        # 2. Merchant matching quality (max 20 pts)
        clamped_merch_conf = max(0.0, min(100.0, merchant_confidence))
        if merchant_match_method == "alias_exact":
            merch_pts = 20.0
            evidence.append("Merchant matched exactly against known subscription catalog.")
        elif merchant_match_method == "alias_keyword":
            merch_pts = 18.0
            evidence.append(f"Merchant matched known brand keyword (match quality {clamped_merch_conf:.1f}/100).")
        elif merchant_match_method == "alias_fuzzy":
            merch_pts = round(20.0 * (clamped_merch_conf / 100.0), 1)
            evidence.append(f"Merchant matched known alias via fuzzy similarity ({clamped_merch_conf:.1f}/100).")
            if clamped_merch_conf < 92.0:
                uncertainties.append("Merchant name relied on fuzzy matching due to narration variations.")
        elif merchant_match_method == "unknown_exact":
            merch_pts = 15.0
            uncertainties.append("Merchant is not in the known catalog; grouped safely by exact cleaned name.")
        else:  # unknown_clustered
            merch_pts = round(14.0 * (clamped_merch_conf / 100.0), 1)
            uncertainties.append(
                f"Unknown merchant variations were clustered using fuzzy similarity ({clamped_merch_conf:.1f}/100)."
            )

        if not is_known_merchant and merch_pts > 15.0:
            merch_pts = 15.0

        # 3. Payment interval consistency (max 25 pts)
        is_regular_freq = frequency not in {"one_time", "irregular"}
        if transaction_count <= 1:
            interval_pts = 0.0
        elif is_regular_freq:
            # Tightness factor gives up to 1.0 when dates align closely, slight deduction on larger drift
            if avg_interval_deviation_days is None:
                tightness = 0.9
            elif avg_interval_deviation_days <= 1.5:
                tightness = 1.0
            elif avg_interval_deviation_days <= 3.5:
                tightness = 0.92
            else:
                tightness = 0.82
                uncertainties.append(
                    f"Payment dates drift by an average of {avg_interval_deviation_days:.1f} days from expected cadence."
                )

            interval_pts = round(25.0 * max(0.0, min(1.0, interval_consistency_ratio)) * tightness, 1)
            evidence.append(
                f"Payment intervals align with a {frequency.replace('_', '-')} schedule "
                f"({interval_consistency_ratio * 100:.0f}% consistency)."
            )
            if interval_consistency_ratio < 1.0:
                uncertainties.append(
                    f"Some intervals deviate from the {frequency.replace('_', '-')} pattern "
                    f"({interval_consistency_ratio * 100:.0f}% matched)."
                )
        else:
            interval_pts = round(6.0 * max(0.0, min(1.0, interval_consistency_ratio)), 1)
            uncertainties.append("Observed intervals do not fit a regular weekly, biweekly, monthly, quarterly, half-yearly, or yearly cycle.")

        # 4. Amount consistency (max 15 pts)
        if price_status == "stable":
            amount_pts = 15.0
            evidence.append("Payment amount remained consistent across transactions.")
        elif price_status in {"price_increased", "price_decreased"}:
            amount_pts = 12.0
            label = "increase" if price_status == "price_increased" else "decrease"
            evidence.append(f"Detected a clear subscription price {label} with otherwise structured pricing.")
            uncertainties.append(f"Amount changed ({label}); verify whether this reflects a plan or tariff update.")
        elif price_status == "variable":
            amount_pts = 7.0
            uncertainties.append("Payment amounts fluctuate across cycles (variable recurring bill).")
        else:  # single_payment
            amount_pts = 5.0

        # 5. Historical pattern strength (max 15 pts)
        if transaction_count <= 1:
            history_pts = 0.0
        elif not is_regular_freq:
            history_pts = 2.0
        else:
            if transaction_count >= 4 and history_span_days >= 60:
                history_pts = 15.0
                evidence.append(f"Observed across {history_span_days} days of transaction history.")
            elif transaction_count >= 3 and history_span_days >= 14:
                history_pts = 13.0
                evidence.append(f"Multi-cycle pattern observed over {history_span_days} days.")
            elif frequency == "yearly" and transaction_count >= 2:
                history_pts = 12.0
                evidence.append(f"Annual renewal pattern spans {history_span_days} days.")
            elif frequency == "half_yearly" and transaction_count >= 2:
                history_pts = 10.0
                evidence.append(f"Half-yearly renewal pattern spans {history_span_days} days.")
            elif frequency == "quarterly" and transaction_count >= 2:
                history_pts = 10.0
                evidence.append(f"Quarterly renewal pattern spans {history_span_days} days.")
            elif transaction_count == 2:
                history_pts = 7.0
            else:
                history_pts = 9.0

        if has_same_day_multiple:
            history_pts = max(0.0, history_pts - 2.0)
            uncertainties.append("Multiple distinct payments occurred on the same day; review for add-on or separate charges.")

        total_raw = count_pts + merch_pts + interval_pts + amount_pts + history_pts
        total_score = round(max(0.0, min(100.0, total_raw)), 1)

        return ConfidenceResult(
            confidence_score=total_score,
            classification=classification,
            score_breakdown={
                "transaction_count": round(count_pts, 1),
                "transaction_count_max": 25.0,
                "merchant_matching": round(merch_pts, 1),
                "merchant_matching_max": 20.0,
                "interval_consistency": round(interval_pts, 1),
                "interval_consistency_max": 25.0,
                "amount_consistency": round(amount_pts, 1),
                "amount_consistency_max": 15.0,
                "historical_pattern": round(history_pts, 1),
                "historical_pattern_max": 15.0,
            },
            supporting_evidence=evidence,
            uncertainty_reasons=uncertainties,
            scoring_method=SCORING_METHOD,
            scoring_disclaimer=SCORING_DISCLAIMER,
        )
