"""Tests for SubscriptionDetector and ConfidenceScorer."""

from services.subscription_detector import SubscriptionDetector
from services.transaction_processor import TransactionProcessor


def _detect_from_csv(csv_text: str):
    processor = TransactionProcessor()
    proc_result = processor.process_csv_text(csv_text)
    detector = SubscriptionDetector()
    candidates, summary = detector.detect(proc_result.transactions)
    by_merchant = {c["merchant"]: c for c in candidates}
    return by_merchant, summary


def test_monthly_price_increase_and_stable_subscriptions():
    csv_data = """transaction_date,transaction_description,transaction_amount,transaction_type,transaction_reference
2026-07-05,NETFLIX.COM,199,debit,R1
2026-08-05,Netflix India,199,debit,R2
2026-09-05,NETFLIX PAYMENT,299,debit,R3
2026-09-05,NETFLIX PAYMENT,299,debit,R3
2026-09-06,NETFLIX REFUND,299,credit,RF1
2026-07-10,SPOTIFY,119,debit,S1
2026-08-10,Spotify Premium,119,debit,S2
2026-09-10,SPOTIFY INDIA,119,debit,S3
"""
    by_merchant, _ = _detect_from_csv(csv_data)

    netflix = by_merchant["NETFLIX"]
    assert netflix["transaction_count"] == 3  # duplicate & refund excluded
    assert netflix["frequency"] == "monthly"
    assert netflix["classification"] == "strong_recurring_candidate"
    assert netflix["amount_analysis"]["price_status"] == "price_increased"
    assert netflix["amount_analysis"]["percentage_change"] == 50.25
    assert 0.0 <= netflix["confidence"]["confidence_score"] <= 100.0
    assert netflix["confidence"]["scoring_method"] == "rule_based_heuristic"

    spotify = by_merchant["SPOTIFY"]
    assert spotify["transaction_count"] == 3
    assert spotify["frequency"] == "monthly"
    assert spotify["classification"] == "strong_recurring_candidate"
    assert spotify["amount_analysis"]["price_status"] == "stable"
    assert 0.0 <= spotify["confidence"]["confidence_score"] <= 100.0


def test_calendar_month_end_clamping_detected_as_monthly():
    csv_data = """transaction_date,transaction_description,transaction_amount,transaction_type
2026-01-31,APPLE ICLOUD,75,debit
2026-02-28,APPLE ICLOUD,75,debit
2026-03-31,APPLE ICLOUD,75,debit
2026-04-30,APPLE ICLOUD,75,debit
"""
    by_merchant, _ = _detect_from_csv(csv_data)
    icloud = by_merchant["APPLE ICLOUD"]
    assert icloud["frequency"] == "monthly"
    assert icloud["classification"] == "strong_recurring_candidate"


def test_weekly_biweekly_quarterly_yearly_detection():
    csv_data = """transaction_date,transaction_description,transaction_amount,transaction_type
2026-08-01,MILKBASKET,350,debit
2026-08-08,MILKBASKET,350,debit
2026-08-15,MILKBASKET,350,debit
2026-08-22,MILKBASKET,350,debit
2026-08-02,URBAN LAUNDRY HUB,420,debit
2026-08-16,URBAN LAUNDRY HUB,420,debit
2026-08-30,URBAN LAUNDRY HUB,420,debit
2026-03-10,HOTSTAR,299,debit
2026-06-10,Disney Plus Hotstar,299,debit
2026-09-10,JIOHOTSTAR,299,debit
2024-09-12,AMAZON PRIME,1499,debit
2025-09-12,Prime Video,1499,debit
2026-09-12,AMZN PRIME,1499,debit
"""
    by_merchant, _ = _detect_from_csv(csv_data)

    assert by_merchant["MILKBASKET"]["frequency"] == "weekly"
    assert by_merchant["URBAN LAUNDRY HUB"]["frequency"] == "biweekly"
    assert by_merchant["DISNEY+ HOTSTAR"]["frequency"] == "quarterly"
    assert by_merchant["AMAZON PRIME"]["frequency"] == "yearly"


def test_two_consistent_transactions_is_possible_recurring():
    csv_data = """transaction_date,transaction_description,transaction_amount,transaction_type
2025-06-20,GOOGLE ONE,1300,debit
2026-06-20,GOOGLE ONE,1300,debit
"""
    by_merchant, _ = _detect_from_csv(csv_data)
    g1 = by_merchant["GOOGLE ONE"]
    assert g1["frequency"] == "yearly"
    assert g1["classification"] == "possible_recurring"
    assert g1["is_recurring_candidate"] is True
    assert g1["is_confirmed_recurring"] is False


def test_one_time_and_irregular_not_classified_as_subscriptions():
    csv_data = """transaction_date,transaction_description,transaction_amount,transaction_type
2026-08-14,BOOKMYSHOW,620,debit
2026-07-04,SHARMA KIRANA STORE,820,debit
2026-07-08,SHARMA KIRANA STORE,415,debit
2026-07-27,SHARMA KIRANA STORE,1290,debit
2026-08-03,SHARMA KIRANA STORE,560,debit
"""
    by_merchant, summary = _detect_from_csv(csv_data)

    bms = by_merchant["BOOKMYSHOW"]
    assert bms["classification"] == "insufficient_evidence"
    assert bms["is_recurring_candidate"] is False
    assert "only 1 transaction" in bms["explanation"].lower()

    kirana = by_merchant["SHARMA KIRANA STORE"]
    assert kirana["frequency"] == "irregular"
    assert kirana["classification"] == "not_confirmed"
    assert kirana["is_recurring_candidate"] is False
    assert "irregular intervals" in kirana["explanation"].lower()

    assert summary.total_detected_recurring == 0
    assert summary.estimated_monthly_recurring_expense == 0.0


def test_variable_utility_bill_is_still_detected_as_recurring():
    csv_data = """transaction_date,transaction_description,transaction_amount,transaction_type
2026-05-08,BESCOM ELECTRICITY,1240,debit
2026-06-08,BESCOM POWER,1580,debit
2026-07-08,BESCOM ELECTRICITY,1190,debit
2026-08-08,BESCOM ELECTRICITY,1620,debit
"""
    by_merchant, _ = _detect_from_csv(csv_data)
    bescom = by_merchant["BESCOM"]
    assert bescom["frequency"] == "monthly"
    assert bescom["is_recurring_candidate"] is True
    assert bescom["amount_analysis"]["price_status"] == "variable"
    assert bescom["amount_analysis"]["has_price_change"] is False
    assert 0.0 <= bescom["confidence"]["confidence_score"] <= 100.0
