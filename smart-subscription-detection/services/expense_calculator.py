"""Recurring expense normalization and expenditure summary calculator.

Strictly excludes one-time and irregular non-confirmed transactions from
recurring expense totals. Separates estimated forward-looking recurring costs
from actual historical expenditure observed in the CSV.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, List

from config.settings import settings


FREQUENCY_TO_MONTHLY_FORMULA: Dict[str, str] = {
    "weekly": "(amount * 52) / 12",
    "biweekly": "(amount * 26) / 12",
    "monthly": "amount",
    "quarterly": "amount / 3",
    "half_yearly": "amount / 6",
    "yearly": "amount / 12",
}


def normalize_to_monthly_equivalent(amount: float, frequency: str) -> float:
    """Convert a per-cycle payment amount into its estimated monthly equivalent."""
    rules = settings.frequency_rules
    if frequency not in rules:
        return 0.0
    periods_per_year = rules[frequency].periods_per_year
    return round((amount * periods_per_year) / 12.0, 2)


def periods_per_year_for_frequency(frequency: str) -> float:
    rules = settings.frequency_rules
    if frequency not in rules:
        return 0.0
    return rules[frequency].periods_per_year


@dataclass
class ExpenseSummary:
    """Complete recurring expense report separating estimates from actual history."""

    currency: str
    total_detected_recurring: int
    confirmed_recurring_count: int
    possible_recurring_count: int
    excluded_non_recurring_count: int
    # Estimated forward-looking recurring expenses (clearly labeled)
    estimated_monthly_recurring_expense: float
    estimated_annual_recurring_expense: float
    confirmed_estimated_monthly_expense: float
    confirmed_estimated_annual_expense: float
    possible_estimated_monthly_expense: float
    possible_estimated_annual_expense: float
    # Actual historical recurring expenditure observed in uploaded CSV
    actual_historical_recurring_spend: float
    actual_historical_non_recurring_debit_spend: float
    actual_historical_total_debit_spend: float
    # Breakdowns
    merchant_wise_expenditure: List[Dict[str, Any]] = field(default_factory=list)
    monthly_subscription_breakdown: List[Dict[str, Any]] = field(default_factory=list)
    potential_cost_changes: List[Dict[str, Any]] = field(default_factory=list)
    assumptions: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "currency": self.currency,
            "counts": {
                "total_detected_recurring": self.total_detected_recurring,
                "confirmed_recurring_count": self.confirmed_recurring_count,
                "possible_recurring_count": self.possible_recurring_count,
                "excluded_non_recurring_count": self.excluded_non_recurring_count,
            },
            "estimates": {
                "label": "Forward-looking estimates normalized to monthly and annual equivalents",
                "estimated_monthly_recurring_expense": self.estimated_monthly_recurring_expense,
                "estimated_annual_recurring_expense": self.estimated_annual_recurring_expense,
                "confirmed_only_monthly_expense": self.confirmed_estimated_monthly_expense,
                "confirmed_only_annual_expense": self.confirmed_estimated_annual_expense,
                "possible_only_monthly_expense": self.possible_estimated_monthly_expense,
                "possible_only_annual_expense": self.possible_estimated_annual_expense,
            },
            "actual_historical_expenditure": {
                "label": "Actual observed debit totals from uploaded non-duplicate, non-refund transactions",
                "actual_recurring_spend": self.actual_historical_recurring_spend,
                "actual_non_recurring_debit_spend": self.actual_historical_non_recurring_debit_spend,
                "actual_total_clean_debit_spend": self.actual_historical_total_debit_spend,
            },
            "merchant_wise_expenditure": self.merchant_wise_expenditure,
            "monthly_subscription_breakdown": self.monthly_subscription_breakdown,
            "potential_cost_changes": self.potential_cost_changes,
            "assumptions": self.assumptions,
        }


class ExpenseCalculator:
    """Calculates monthly/annual recurring equivalents and historical breakdowns."""

    def __init__(self, currency: str | None = None) -> None:
        self.currency = currency or settings.default_currency

    def calculate(self, candidates: List[Dict[str, Any]]) -> ExpenseSummary:
        """Compute full expense summary from detector candidate dictionaries."""
        confirmed_monthly = 0.0
        possible_monthly = 0.0
        actual_recurring_total = 0.0
        actual_non_recurring_total = 0.0

        confirmed_count = 0
        possible_count = 0
        excluded_count = 0

        merchant_wise: List[Dict[str, Any]] = []
        monthly_buckets: Dict[str, Dict[str, Any]] = defaultdict(
            lambda: {"actual_spend": 0.0, "transaction_count": 0, "merchants": set()}
        )
        cost_changes: List[Dict[str, Any]] = []

        for item in candidates:
            classification = item["classification"]
            frequency = item["frequency"]
            amount_info = item["amount_analysis"]
            is_recurring_candidate = bool(item["is_recurring_candidate"])
            actual_spend = float(amount_info["total_historical_amount"])

            if not is_recurring_candidate or frequency not in FREQUENCY_TO_MONTHLY_FORMULA:
                excluded_count += 1
                actual_non_recurring_total += actual_spend
                continue

            # Fixed/step-changed subscriptions use latest_amount; variable bills use average_amount
            if amount_info["price_status"] == "variable":
                basis_amount = float(amount_info["average_amount"])
                basis_label = "average_amount"
            else:
                basis_amount = float(amount_info["latest_amount"])
                basis_label = "latest_amount"

            monthly_eq = normalize_to_monthly_equivalent(basis_amount, frequency)
            annual_eq = round(monthly_eq * 12.0, 2)

            if classification == "strong_recurring_candidate":
                confirmed_count += 1
                confirmed_monthly += monthly_eq
            else:
                possible_count += 1
                possible_monthly += monthly_eq

            actual_recurring_total += actual_spend

            merchant_wise.append(
                {
                    "merchant": item["merchant"],
                    "category": item["category"],
                    "classification": classification,
                    "frequency": frequency,
                    "price_status": amount_info["price_status"],
                    "normalization_basis": basis_label,
                    "basis_amount": round(basis_amount, 2),
                    "latest_amount": round(float(amount_info["latest_amount"]), 2),
                    "average_amount": round(float(amount_info["average_amount"]), 2),
                    "estimated_monthly_equivalent": monthly_eq,
                    "estimated_annual_equivalent": annual_eq,
                    "actual_historical_spend": round(actual_spend, 2),
                    "transaction_count": item["transaction_count"],
                }
            )

            # Populate actual historical monthly breakdown from each underlying transaction
            for txn in item["transactions"]:
                month_key = txn["transaction_date"][:7]  # YYYY-MM
                bucket = monthly_buckets[month_key]
                bucket["actual_spend"] += float(txn["amount"])
                bucket["transaction_count"] += 1
                bucket["merchants"].add(item["merchant"])

            # Collect confirmed price increases / decreases
            if amount_info["has_price_change"]:
                diff = float(amount_info["absolute_difference"])
                ppy = periods_per_year_for_frequency(frequency)
                annual_impact = round(diff * ppy, 2)
                cost_changes.append(
                    {
                        "merchant": item["merchant"],
                        "frequency": frequency,
                        "price_status": amount_info["price_status"],
                        "previous_amount": amount_info["previous_amount"],
                        "latest_amount": amount_info["latest_amount"],
                        "absolute_difference": amount_info["absolute_difference"],
                        "percentage_change": amount_info["percentage_change"],
                        "estimated_annual_impact": annual_impact,
                        "explanation": amount_info["explanation"],
                    }
                )

        # Sort merchant-wise expenditure descending by estimated monthly equivalent
        merchant_wise.sort(key=lambda x: x["estimated_monthly_equivalent"], reverse=True)
        cost_changes.sort(key=lambda x: abs(x["estimated_annual_impact"]), reverse=True)

        monthly_breakdown = [
            {
                "month": month_key,
                "actual_recurring_spend": round(data["actual_spend"], 2),
                "transaction_count": data["transaction_count"],
                "merchants": sorted(data["merchants"]),
            }
            for month_key, data in sorted(monthly_buckets.items())
        ]

        total_monthly = round(confirmed_monthly + possible_monthly, 2)
        total_annual = round(total_monthly * 12.0, 2)
        confirmed_monthly = round(confirmed_monthly, 2)
        confirmed_annual = round(confirmed_monthly * 12.0, 2)
        possible_monthly = round(possible_monthly, 2)
        possible_annual = round(possible_monthly * 12.0, 2)

        actual_recurring_total = round(actual_recurring_total, 2)
        actual_non_recurring_total = round(actual_non_recurring_total, 2)
        actual_total_debit = round(actual_recurring_total + actual_non_recurring_total, 2)

        assumptions = [
            "Weekly normalized to monthly equivalent: (amount * 52) / 12.",
            "Biweekly normalized to monthly equivalent: (amount * 26) / 12.",
            "Monthly normalized to monthly equivalent: amount.",
            "Quarterly normalized to monthly equivalent: amount / 3.",
            "Half-yearly normalized to monthly equivalent: amount / 6.",
            "Yearly normalized to monthly equivalent: amount / 12.",
            "Fixed and step-changed subscriptions use latest_amount as the run-rate estimate; "
            "variable recurring bills use average_amount.",
            "Estimated annual expense = estimated_monthly_recurring_expense * 12.",
            "One-time and irregular (not_confirmed) transactions are strictly excluded from recurring expense totals.",
            "Credits, refunds, reversals, and exact duplicate transactions are excluded prior to calculation.",
        ]

        return ExpenseSummary(
            currency=self.currency,
            total_detected_recurring=confirmed_count + possible_count,
            confirmed_recurring_count=confirmed_count,
            possible_recurring_count=possible_count,
            excluded_non_recurring_count=excluded_count,
            estimated_monthly_recurring_expense=total_monthly,
            estimated_annual_recurring_expense=total_annual,
            confirmed_estimated_monthly_expense=confirmed_monthly,
            confirmed_estimated_annual_expense=confirmed_annual,
            possible_estimated_monthly_expense=possible_monthly,
            possible_estimated_annual_expense=possible_annual,
            actual_historical_recurring_spend=actual_recurring_total,
            actual_historical_non_recurring_debit_spend=actual_non_recurring_total,
            actual_historical_total_debit_spend=actual_total_debit,
            merchant_wise_expenditure=merchant_wise,
            monthly_subscription_breakdown=monthly_breakdown,
            potential_cost_changes=cost_changes,
            assumptions=assumptions,
        )
