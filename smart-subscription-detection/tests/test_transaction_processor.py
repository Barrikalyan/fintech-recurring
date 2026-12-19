"""Tests for TransactionProcessor."""

from pathlib import Path

import pytest

from services.transaction_processor import (
    TransactionProcessor,
    TransactionValidationError,
)


def test_duplicate_detection_with_and_without_reference():
    csv_data = """transaction_date,transaction_description,transaction_amount,transaction_type,transaction_reference
2026-09-05,NETFLIX PAYMENT,299.00,debit,REF100
2026-09-05,NETFLIX PAYMENT,299.00,debit,REF100
2026-09-14,BLUE TOKAI CAFE,280.00,debit,TXN001
2026-09-14,BLUE TOKAI CAFE,280.00,debit,TXN002
2026-08-10,Spotify Premium,119.00,debit,
2026-08-10,Spotify Premium,119.00,debit,
"""
    processor = TransactionProcessor()
    result = processor.process_csv_text(csv_data, filename="dup_test.csv")

    assert result.total_rows == 6
    assert result.valid_count == 6
    assert result.duplicate_count == 2
    assert result.debit_count == 4

    # Legitimate same-day cafe payments with different refs must both remain eligible
    cafe_txns = [t for t in result.transactions if "BLUE TOKAI" in t.description]
    assert len(cafe_txns) == 2
    assert all(t.is_duplicate is False for t in cafe_txns)
    assert all(t.eligible_for_detection is True for t in cafe_txns)


def test_credits_and_refunds_excluded_from_detection():
    csv_data = """transaction_date,transaction_description,transaction_amount,transaction_type,transaction_reference
2026-09-01,SALARY ACME,85000.00,credit,SAL1
2026-09-06,NETFLIX REFUND,299.00,credit,RF1
2026-09-07,SWIGGY REVERSAL TXN,450.00,debit,REV1
2026-09-05,NETFLIX.COM,299.00,debit,TX1
"""
    processor = TransactionProcessor()
    result = processor.process_csv_text(csv_data)

    assert result.credit_count == 2
    assert result.refund_count == 2
    assert result.debit_count == 1
    assert result.clean_debit_transactions[0].description == "NETFLIX.COM"


def test_invalid_records_reported_safely():
    csv_data = """transaction_date,transaction_description,transaction_amount,transaction_type
2026-02-30,BAD DATE,199.00,debit
2026-09-10,,499.00,debit
2026-09-11,NEG AMT,-100.00,debit
2026-09-12,ZERO AMT,0,debit
2026-09-13,TEXT AMT,abc,debit
2026-09-14,BAD TYPE,199.00,wire
2026-09-15,SPOTIFY,119.00,debit
"""
    processor = TransactionProcessor()
    result = processor.process_csv_text(csv_data)

    assert result.total_rows == 7
    assert result.invalid_count == 6
    assert result.valid_count == 1
    assert result.debit_count == 1
    assert len(result.invalid_records) == 6
    assert all(rec.errors for rec in result.invalid_records)


def test_missing_required_columns_raises_validation_error():
    csv_data = """date,amount
2026-09-01,199.00
"""
    processor = TransactionProcessor()
    with pytest.raises(TransactionValidationError):
        processor.process_csv_text(csv_data)


def test_date_and_currency_amount_normalization():
    csv_data = """txn_date,narration,amt,dr_cr
05/07/2026,NETFLIX.COM,"₹199.00",DR
05-Aug-2026,Netflix India,"INR 1,299.50",debit
2026-09-05,SPOTIFY,"119",d
"""
    processor = TransactionProcessor()
    result = processor.process_csv_text(csv_data)

    assert result.invalid_count == 0
    assert [t.transaction_date for t in result.transactions] == [
        "2026-07-05",
        "2026-08-05",
        "2026-09-05",
    ]
    assert [t.amount for t in result.transactions] == [199.0, 1299.5, 119.0]
    assert all(t.transaction_type == "debit" for t in result.transactions)


def test_empty_and_binary_file_rejected():
    processor = TransactionProcessor()
    with pytest.raises(TransactionValidationError):
        processor.process_csv_bytes(b"")
    with pytest.raises(TransactionValidationError):
        processor.process_csv_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")


def test_sample_dataset_loads_cleanly():
    sample_path = Path(__file__).resolve().parent.parent / "data" / "sample_transactions.csv"
    processor = TransactionProcessor()
    result = processor.process_csv_bytes(sample_path.read_bytes(), filename=sample_path.name)

    assert result.total_rows >= 80
    assert result.invalid_count == 6
    assert result.duplicate_count == 3
    assert result.credit_count == 6
    assert result.refund_count == 3
    assert result.debit_count > 50
