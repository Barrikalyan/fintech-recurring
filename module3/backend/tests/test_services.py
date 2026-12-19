import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from services.transaction_cleaner import clean_merchant_name, parse_amount, parse_date, parse_and_clean_csv
from services.price_detector import detect_price_increases
from services.duplicate_detector import detect_duplicate_payments
from services.anomaly_detector import detect_anomalies


def test_cleaner_normalizes_known_merchants_and_amounts():
    assert clean_merchant_name("NETFLIX.COM *4821") == "Netflix"
    assert clean_merchant_name("SPOTIFY INDIA") == "Spotify"
    assert parse_amount("₹1,299.50") == (1299.5, None)
    assert parse_amount("0") == (None, "Amount must be greater than zero: 0.0.")


def test_cleaner_parses_dates_and_rejects_invalid_rows():
    assert parse_date("2026-09-05") == ("2026-09-05", None)
    csv_bytes = (
        b"transaction_id,merchant,amount,date\n"
        b"T1,Netflix,199,2026-07-01\n"
        b",Spotify,119,2026-07-02\n"
        b"T3,Spotify,not-a-number,2026-07-03\n"
    )
    result = parse_and_clean_csv(csv_bytes)
    assert result["imported_count"] == 1
    assert result["rejected_count"] == 2


def test_price_increase_is_detected_and_decrease_is_ignored():
    txns = [
        {"transaction_id": "1", "merchant": "Netflix", "amount": 199, "date": "2026-07-01"},
        {"transaction_id": "2", "merchant": "Netflix", "amount": 299, "date": "2026-09-01"},
        {"transaction_id": "3", "merchant": "Netflix", "amount": 179, "date": "2026-10-01"},
    ]
    alerts = detect_price_increases(txns)
    assert len(alerts) == 1
    assert alerts[0]["previous_amount"] == 199
    assert alerts[0]["current_amount"] == 299
    assert alerts[0]["percentage_change"] == 50.25


def test_duplicate_payment_requires_matching_merchant_amount_and_date():
    txns = [
        {"transaction_id": "1", "merchant": "Spotify", "amount": 119, "date": "2026-10-15"},
        {"transaction_id": "2", "merchant": "Spotify", "amount": 119, "date": "2026-10-15"},
    ]
    alerts = detect_duplicate_payments(txns)
    assert len(alerts) == 1
    assert alerts[0]["metadata"]["matching_count"] == 2
    assert set(alerts[0]["related_transaction_ids"]) == {"1", "2"}


def test_small_dataset_anomaly_fallback_is_safe():
    txns = [
        {"transaction_id": "1", "merchant": "Netflix", "amount": 199, "date": "2026-07-01"},
        {"transaction_id": "2", "merchant": "Netflix", "amount": 199, "date": "2026-08-01"},
        {"transaction_id": "3", "merchant": "New Store", "amount": 5000, "date": "2026-09-01"},
    ]
    alerts = detect_anomalies(txns)
    assert isinstance(alerts, list)
    assert any(a["merchant"] == "New Store" for a in alerts)


def test_uniform_dataset_returns_no_anomalies():
    txns = [
        {"transaction_id": str(i), "merchant": "Netflix", "amount": 199, "date": f"2026-0{i+1}-01"}
        for i in range(6)
    ]
    assert detect_anomalies(txns) == []


def test_price_increase_handles_invalid_and_non_positive_amounts_safely():
    txns = [
        {"transaction_id": "1", "merchant": "Netflix", "amount": "not-a-number", "date": "2026-07-01"},
        {"transaction_id": "2", "merchant": "Netflix", "amount": -299, "date": "2026-08-01"},
        {"transaction_id": "3", "merchant": "Netflix", "amount": float("nan"), "date": "2026-09-01"},
    ]
    assert detect_price_increases(txns) == []


def test_duplicate_payment_ignores_repeated_same_transaction_id():
    txns = [
        {"transaction_id": "SPOT-1", "merchant": "Spotify", "amount": 119, "date": "2026-10-15"},
        {"transaction_id": "SPOT-1", "merchant": "Spotify", "amount": 119, "date": "2026-10-15"},
    ]
    assert detect_duplicate_payments(txns) == []


def test_duplicate_payment_within_one_day_window_is_flagged():
    txns = [
        {"transaction_id": "1", "merchant": "Spotify", "amount": 119, "date": "2026-10-15"},
        {"transaction_id": "2", "merchant": "Spotify", "amount": 119, "date": "2026-10-16"},
        {"transaction_id": "3", "merchant": "Netflix", "amount": 199, "date": "2026-10-15"},
        {"transaction_id": "4", "merchant": "Netflix", "amount": 199, "date": "2026-11-15"},
    ]
    alerts = detect_duplicate_payments(txns)
    assert len(alerts) == 1
    assert alerts[0]["merchant"] == "Spotify"


def test_anomaly_detection_handles_invalid_values_without_crashing():
    txns = [
        {"transaction_id": "1", "merchant": "Netflix", "amount": "bad", "date": "2026-07-01"},
        {"transaction_id": "2", "merchant": "", "amount": 199, "date": "2026-08-01"},
        {"transaction_id": "3", "merchant": "Google", "amount": float("inf"), "date": "2026-09-01"},
    ]
    assert detect_anomalies(txns) == []


def test_anomaly_detection_flags_large_transaction_in_normal_dataset():
    txns = [
        {"transaction_id": "1", "merchant": "Netflix", "amount": 199, "date": "2026-07-01"},
        {"transaction_id": "2", "merchant": "Spotify", "amount": 119, "date": "2026-07-02"},
        {"transaction_id": "3", "merchant": "Google Storage", "amount": 149, "date": "2026-07-03"},
        {"transaction_id": "4", "merchant": "YouTube", "amount": 299, "date": "2026-07-04"},
        {"transaction_id": "5", "merchant": "Unknown Store", "amount": 5000, "date": "2026-07-05"},
        {"transaction_id": "6", "merchant": "Netflix", "amount": 199, "date": "2026-08-01"},
        {"transaction_id": "7", "merchant": "Spotify", "amount": 119, "date": "2026-08-02"},
        {"transaction_id": "8", "merchant": "Google Storage", "amount": 149, "date": "2026-08-03"},
    ]
    alerts = detect_anomalies(txns)
    assert any(a["merchant"] == "Unknown Store" and a["current_amount"] == 5000 for a in alerts)


def test_anomaly_detection_empty_and_insufficient_data_are_safe():
    assert detect_anomalies([]) == []
    assert detect_anomalies([
        {"transaction_id": "1", "merchant": "Netflix", "amount": 199, "date": "2026-07-01"},
        {"transaction_id": "2", "merchant": "Spotify", "amount": 119, "date": "2026-07-02"},
    ]) == []
