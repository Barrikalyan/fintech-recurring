"""Tests for ExpenseCalculator."""

import pytest

from services.expense_calculator import ExpenseCalculator, normalize_to_monthly_equivalent


def test_frequency_normalization_formulas():
    assert normalize_to_monthly_equivalent(100.0, "weekly") == pytest.approx((100.0 * 52) / 12, abs=0.01)
    assert normalize_to_monthly_equivalent(100.0, "biweekly") == pytest.approx((100.0 * 26) / 12, abs=0.01)
    assert normalize_to_monthly_equivalent(199.0, "monthly") == 199.0
    assert normalize_to_monthly_equivalent(300.0, "quarterly") == 100.0
    assert normalize_to_monthly_equivalent(600.0, "half_yearly") == 100.0
    assert normalize_to_monthly_equivalent(1200.0, "yearly") == 100.0
    assert normalize_to_monthly_equivalent(500.0, "one_time") == 0.0


def test_expense_summary_excludes_one_time_and_tracks_cost_changes():
    candidates = [
        {
            "merchant": "NETFLIX",
            "category": "Streaming",
            "classification": "strong_recurring_candidate",
            "frequency": "monthly",
            "is_recurring_candidate": True,
            "is_confirmed_recurring": True,
            "transaction_count": 3,
            "amount_analysis": {
                "latest_amount": 299.0,
                "previous_amount": 199.0,
                "average_amount": 232.33,
                "total_historical_amount": 697.0,
                "price_status": "price_increased",
                "has_price_change": True,
                "absolute_difference": 100.0,
                "percentage_change": 50.25,
                "explanation": "Payment increased from ₹199.00 to ₹299.00.",
            },
            "transactions": [
                {"transaction_date": "2026-07-05", "amount": 199.0},
                {"transaction_date": "2026-08-05", "amount": 199.0},
                {"transaction_date": "2026-09-05", "amount": 299.0},
            ],
        },
        {
            "merchant": "AMAZON PRIME",
            "category": "Streaming",
            "classification": "possible_recurring",
            "frequency": "yearly",
            "is_recurring_candidate": True,
            "is_confirmed_recurring": False,
            "transaction_count": 2,
            "amount_analysis": {
                "latest_amount": 1200.0,
                "previous_amount": 1200.0,
                "average_amount": 1200.0,
                "total_historical_amount": 2400.0,
                "price_status": "stable",
                "has_price_change": False,
                "absolute_difference": 0.0,
                "percentage_change": 0.0,
                "explanation": "Stable",
            },
            "transactions": [
                {"transaction_date": "2025-09-12", "amount": 1200.0},
                {"transaction_date": "2026-09-12", "amount": 1200.0},
            ],
        },
        {
            "merchant": "BESCOM",
            "category": "Utilities",
            "classification": "strong_recurring_candidate",
            "frequency": "monthly",
            "is_recurring_candidate": True,
            "is_confirmed_recurring": True,
            "transaction_count": 3,
            "amount_analysis": {
                "latest_amount": 1600.0,
                "previous_amount": 1200.0,
                "average_amount": 1400.0,
                "total_historical_amount": 4200.0,
                "price_status": "variable",
                "has_price_change": False,
                "absolute_difference": 400.0,
                "percentage_change": 33.33,
                "explanation": "Variable",
            },
            "transactions": [
                {"transaction_date": "2026-07-08", "amount": 1400.0},
                {"transaction_date": "2026-08-08", "amount": 1200.0},
                {"transaction_date": "2026-09-08", "amount": 1600.0},
            ],
        },
        {
            "merchant": "DECATHLON",
            "category": "Unknown",
            "classification": "insufficient_evidence",
            "frequency": "one_time",
            "is_recurring_candidate": False,
            "is_confirmed_recurring": False,
            "transaction_count": 1,
            "amount_analysis": {
                "latest_amount": 5000.0,
                "previous_amount": None,
                "average_amount": 5000.0,
                "total_historical_amount": 5000.0,
                "price_status": "single_payment",
                "has_price_change": False,
                "absolute_difference": 0.0,
                "percentage_change": 0.0,
                "explanation": "Single",
            },
            "transactions": [
                {"transaction_date": "2026-08-20", "amount": 5000.0},
            ],
        },
    ]

    summary = ExpenseCalculator(currency="INR").calculate(candidates)

    # Monthly = NETFLIX (299 latest) + BESCOM (1400 average) + AMAZON PRIME (100 monthly eq) = 1799
    assert summary.total_detected_recurring == 3
    assert summary.confirmed_recurring_count == 2
    assert summary.possible_recurring_count == 1
    assert summary.excluded_non_recurring_count == 1
    assert summary.confirmed_estimated_monthly_expense == 1699.0
    assert summary.possible_estimated_monthly_expense == 100.0
    assert summary.estimated_monthly_recurring_expense == 1799.0
    assert summary.estimated_annual_recurring_expense == 21588.0

    # One-time ₹5000 must stay ONLY in non-recurring historical spend
    assert summary.actual_historical_recurring_spend == 7297.0
    assert summary.actual_historical_non_recurring_debit_spend == 5000.0
    assert summary.actual_historical_total_debit_spend == 12297.0

    assert len(summary.potential_cost_changes) == 1
    assert summary.potential_cost_changes[0]["merchant"] == "NETFLIX"
    assert summary.potential_cost_changes[0]["estimated_annual_impact"] == 1200.0
