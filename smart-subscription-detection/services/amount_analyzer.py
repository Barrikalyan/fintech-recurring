"""Subscription amount and price change analysis service.

Analyzes chronologically sorted payment amounts per merchant to distinguish:
- stable subscription pricing
- confirmed step price increases
- confirmed step price decreases
- variable recurring bills (e.g., usage-based utility charges)
- single payments
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

import numpy as np

from config.settings import settings


@dataclass(frozen=True)
class AmountAnalysis:
    """Structured amount statistics and price-change classification."""

    first_amount: float
    previous_amount: Optional[float]
    latest_amount: float
    average_amount: float
    min_amount: float
    max_amount: float
    total_historical_amount: float
    std_dev: float
    coefficient_of_variation: float
    absolute_difference: float
    percentage_change: float
    price_status: str  # stable | price_increased | price_decreased | variable | single_payment
    is_amount_consistent: bool
    has_price_change: bool
    explanation: str

    def to_dict(self) -> dict:
        return {
            "first_amount": self.first_amount,
            "previous_amount": self.previous_amount,
            "latest_amount": self.latest_amount,
            "average_amount": self.average_amount,
            "min_amount": self.min_amount,
            "max_amount": self.max_amount,
            "total_historical_amount": self.total_historical_amount,
            "std_dev": self.std_dev,
            "coefficient_of_variation": self.coefficient_of_variation,
            "absolute_difference": self.absolute_difference,
            "percentage_change": self.percentage_change,
            "price_status": self.price_status,
            "is_amount_consistent": self.is_amount_consistent,
            "has_price_change": self.has_price_change,
            "explanation": self.explanation,
        }


def _count_directional_reversals(amounts: List[float], tolerance_pct: float) -> int:
    """Count sign changes between consecutive meaningful price movements."""
    signs: List[int] = []
    for i in range(1, len(amounts)):
        prev = amounts[i - 1]
        curr = amounts[i]
        if prev == 0:
            continue
        pct = ((curr - prev) / prev) * 100.0
        if abs(pct) <= tolerance_pct:
            continue
        signs.append(1 if pct > 0 else -1)

    reversals = 0
    for i in range(1, len(signs)):
        if signs[i] != signs[i - 1]:
            reversals += 1
    return reversals


def _has_repeated_tier(amounts: List[float], tolerance_pct: float) -> bool:
    """Check whether at least two consecutive payments share approximately the same price."""
    for i in range(1, len(amounts)):
        base = max(abs(amounts[i - 1]), abs(amounts[i]), 1e-9)
        if (abs(amounts[i] - amounts[i - 1]) / base) * 100.0 <= tolerance_pct:
            return True
    return False


class AmountAnalyzer:
    """Analyzes historical payment amounts for price changes and variability."""

    def __init__(
        self,
        stable_tolerance_pct: float | None = None,
        variable_cv_threshold: float | None = None,
    ) -> None:
        self.stable_tolerance_pct = (
            settings.amount_stable_tolerance_pct
            if stable_tolerance_pct is None
            else float(stable_tolerance_pct)
        )
        self.variable_cv_threshold = (
            settings.amount_variable_cv_threshold
            if variable_cv_threshold is None
            else float(variable_cv_threshold)
        )

    def analyze(
        self,
        amounts: List[float],
        merchant_category: str = "Unknown",
        currency_symbol: str = "₹",
    ) -> AmountAnalysis:
        """Analyze a chronologically ordered list of positive transaction amounts."""
        if not amounts:
            raise ValueError("Cannot analyze an empty list of transaction amounts.")

        arr = np.array(amounts, dtype=float)
        n = len(amounts)

        first_amount = round(float(amounts[0]), 2)
        previous_amount = round(float(amounts[-2]), 2) if n >= 2 else None
        latest_amount = round(float(amounts[-1]), 2)
        average_amount = round(float(np.mean(arr)), 2)
        min_amount = round(float(np.min(arr)), 2)
        max_amount = round(float(np.max(arr)), 2)
        total_historical = round(float(np.sum(arr)), 2)
        std_dev = round(float(np.std(arr, ddof=0)), 2)
        cv = round(float(std_dev / average_amount), 4) if average_amount > 0 else 0.0

        if n == 1:
            return AmountAnalysis(
                first_amount=first_amount,
                previous_amount=None,
                latest_amount=latest_amount,
                average_amount=average_amount,
                min_amount=min_amount,
                max_amount=max_amount,
                total_historical_amount=total_historical,
                std_dev=0.0,
                coefficient_of_variation=0.0,
                absolute_difference=0.0,
                percentage_change=0.0,
                price_status="single_payment",
                is_amount_consistent=False,
                has_price_change=False,
                explanation=f"Only one payment of {currency_symbol}{latest_amount:.2f} was recorded.",
            )

        abs_diff = round(latest_amount - previous_amount, 2)
        pct_change = (
            round(((latest_amount - previous_amount) / previous_amount) * 100.0, 2)
            if previous_amount > 0
            else 0.0
        )

        # Range relative to average — robust check for stability across all payments
        spread_pct = ((max_amount - min_amount) / average_amount) * 100.0 if average_amount > 0 else 0.0

        if spread_pct <= self.stable_tolerance_pct:
            return AmountAnalysis(
                first_amount=first_amount,
                previous_amount=previous_amount,
                latest_amount=latest_amount,
                average_amount=average_amount,
                min_amount=min_amount,
                max_amount=max_amount,
                total_historical_amount=total_historical,
                std_dev=std_dev,
                coefficient_of_variation=cv,
                absolute_difference=abs_diff,
                percentage_change=pct_change,
                price_status="stable",
                is_amount_consistent=True,
                has_price_change=False,
                explanation=(
                    f"Amount remained stable around {currency_symbol}{average_amount:.2f} "
                    f"(range {currency_symbol}{min_amount:.2f}–{currency_symbol}{max_amount:.2f})."
                ),
            )

        reversals = _count_directional_reversals(amounts, self.stable_tolerance_pct)
        has_plateau = _has_repeated_tier(amounts, self.stable_tolerance_pct)
        is_utility = merchant_category.lower() in {"utilities", "groceries & delivery"}

        # Detect variable recurring bills BEFORE labeling as a confirmed price increase/decrease.
        # Signals of variability:
        #   - Payment amounts oscillate up and down (reversals >= 1)
        #   - Usage-based utility category without a repeated fixed pricing tier
        #   - 3+ all-distinct changing amounts with meaningful variance and no flat baseline
        is_variable = (
            reversals >= 1
            or (is_utility and not has_plateau)
            or (n >= 3 and not has_plateau and cv >= self.variable_cv_threshold * 0.5)
            or (n >= 4 and not has_plateau)
        )

        if is_variable:
            explanation = (
                f"Amounts fluctuate between {currency_symbol}{min_amount:.2f} and "
                f"{currency_symbol}{max_amount:.2f} (average {currency_symbol}{average_amount:.2f}, "
                f"CV {cv:.2f}). Classified as a variable recurring payment rather than a "
                "confirmed subscription price change."
            )
            return AmountAnalysis(
                first_amount=first_amount,
                previous_amount=previous_amount,
                latest_amount=latest_amount,
                average_amount=average_amount,
                min_amount=min_amount,
                max_amount=max_amount,
                total_historical_amount=total_historical,
                std_dev=std_dev,
                coefficient_of_variation=cv,
                absolute_difference=abs_diff,
                percentage_change=pct_change,
                price_status="variable",
                is_amount_consistent=False,
                has_price_change=False,
                explanation=explanation,
            )

        # Clean step change (increase or decrease) relative to previous payment
        # (If the latest step stayed flat after an earlier tier change, compare first -> latest.)
        effective_prev = previous_amount
        effective_diff = abs_diff
        effective_pct = pct_change
        if abs(pct_change) <= self.stable_tolerance_pct:
            effective_prev = first_amount
            effective_diff = round(latest_amount - first_amount, 2)
            effective_pct = (
                round(((latest_amount - first_amount) / first_amount) * 100.0, 2)
                if first_amount > 0
                else 0.0
            )

        if effective_diff > 0:
            price_status = "price_increased"
            direction = "increased"
            sign_word = "+"
        elif effective_diff < 0:
            price_status = "price_decreased"
            direction = "decreased"
            sign_word = ""
        else:
            price_status = "stable"
            direction = "remained stable"
            sign_word = ""

        if price_status == "stable":
            explanation = f"Amount remained stable around {currency_symbol}{average_amount:.2f}."
        else:
            explanation = (
                f"Payment {direction} from {currency_symbol}{effective_prev:.2f} to "
                f"{currency_symbol}{latest_amount:.2f} "
                f"({sign_word}{currency_symbol}{effective_diff:.2f}, "
                f"{sign_word}{effective_pct:.2f}%)."
            )
            if n == 2:
                explanation += " Note: based on only 2 payments; verify on the next cycle."

        return AmountAnalysis(
            first_amount=first_amount,
            previous_amount=previous_amount,
            latest_amount=latest_amount,
            average_amount=average_amount,
            min_amount=min_amount,
            max_amount=max_amount,
            total_historical_amount=total_historical,
            std_dev=std_dev,
            coefficient_of_variation=cv,
            absolute_difference=effective_diff,
            percentage_change=effective_pct,
            price_status=price_status,
            is_amount_consistent=True,
            has_price_change=price_status in {"price_increased", "price_decreased"},
            explanation=explanation,
        )
