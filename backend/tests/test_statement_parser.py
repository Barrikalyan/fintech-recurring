from datetime import date, timedelta
from decimal import Decimal
import io

from openpyxl import Workbook
import pytest

from app.services.statement_parser import StatementParseError, parse_statement_bytes


def _to_xlsx_bytes(rows: list[list[object]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_parse_canonical_and_user_sample_csv() -> None:
    csv_text = (
        "transaction_date,transaction_description,transaction_amount,transaction_type,transaction_reference,currency,merchant_name\n"
        "2026-12-05,NETFLIX.COM*MUM,199.00,debit,UTR1001,INR,SHOULD_BE_IGNORED\n"
        "06-12-2026,SALARY CREDIT,\"₹85,000.50\",credit,UTR1002,\n"
    )
    res = parse_statement_bytes(csv_text.encode("utf-8"), ".csv")
    assert res.total_rows == 2
    assert len(res.rejected_rows) == 0
    assert res.valid_rows[0].transaction_date == date(2026, 12, 5)
    assert res.valid_rows[0].amount == Decimal("199.00")
    assert res.valid_rows[0].transaction_type == "DEBIT"
    assert res.valid_rows[0].reference_id == "UTR1001"
    assert res.valid_rows[1].transaction_date == date(2026, 12, 6)
    assert res.valid_rows[1].amount == Decimal("85000.50")
    assert res.valid_rows[1].transaction_type == "CREDIT"


def test_parse_preamble_semicolon_debit_credit_blank_and_footer() -> None:
    csv_text = (
        "Bank Name: Demo Bank\n"
        "Account Holder: Test User\n"
        "\n"
        "Txn Date;Particulars;Withdrawal;Deposit;Ref No\n"
        "05/11/2026;SPOTIFY INDIA;119.00;;REF01\n"
        ";;;;\n"
        "06/11/2026;REFUND;;Rs 50.00;REF02\n"
        ";Closing Balance;;10000.00;\n"
    )
    res = parse_statement_bytes(csv_text.encode("utf-8-sig"), ".csv")
    assert res.total_rows == 2
    assert len(res.valid_rows) == 2
    assert len(res.rejected_rows) == 0
    assert res.valid_rows[0].transaction_date == date(2026, 11, 5)
    assert res.valid_rows[0].transaction_type == "DEBIT"
    assert res.valid_rows[1].transaction_type == "CREDIT"
    assert res.valid_rows[1].amount == Decimal("50.00")


def test_parse_signed_amount_without_type_and_xlsx() -> None:
    xlsx_bytes = _to_xlsx_bytes(
        [
            ["Statement Export"],
            ["Value Date", "Narration", "Amount", "Merchant_Name"],
            ["2026-12-01", "BLINKIT GROCERY", "-450.25", "Fake"],
            ["2026-12-02", "CASHBACK", "125.00", "Fake"],
        ]
    )
    res = parse_statement_bytes(xlsx_bytes, ".xlsx")
    assert len(res.valid_rows) == 2
    assert res.valid_rows[0].transaction_type == "DEBIT"
    assert res.valid_rows[0].amount == Decimal("450.25")
    assert res.valid_rows[1].transaction_type == "CREDIT"
    assert res.valid_rows[1].amount == Decimal("125.00")


def test_parse_rejection_reasons() -> None:
    future_date = (date.today() + timedelta(days=5)).isoformat()
    csv_text = (
        "transaction_date,transaction_description,transaction_amount,transaction_type,currency\n"
        "2026-12-01,USD CHARGE,100.00,debit,USD\n"
        ",MISSING DATE,100.00,debit,INR\n"
        "31-02-2026,BAD DATE,100.00,debit,INR\n"
        "1999-12-31,OLD DATE,100.00,debit,INR\n"
        f"{future_date},FUTURE DATE,100.00,debit,INR\n"
        "2026-12-01,,100.00,debit,INR\n"
        "2026-12-01,NON NUMERIC,abc,debit,INR\n"
        "2026-12-01,ZERO AMT,0.00,debit,INR\n"
        "2026-12-01,TOO MANY DECIMALS,10.125,debit,INR\n"
        "2026-12-01,CONFLICT SIGN,-50.00,debit,INR\n"
        "2026-12-01,BAD TYPE,50.00,transfer,INR\n"
        "2026-12-01,MISSING TYPE,50.00,,INR\n"
    )
    res = parse_statement_bytes(csv_text.encode("utf-8"), ".csv")
    assert len(res.valid_rows) == 0
    codes = [r["reason_code"] for r in res.rejected_rows]
    assert codes == [
        "UNSUPPORTED_CURRENCY",
        "MISSING_DATE",
        "INVALID_DATE",
        "DATE_OUT_OF_RANGE",
        "DATE_OUT_OF_RANGE",
        "MISSING_DESCRIPTION",
        "INVALID_AMOUNT",
        "ZERO_AMOUNT",
        "INVALID_PRECISION",
        "CONFLICTING_SIGN_AND_TYPE",
        "INVALID_TYPE",
        "MISSING_TYPE",
    ]


def test_parse_debit_credit_both_filled_or_both_empty_rejected() -> None:
    csv_text = (
        "date,description,debit,credit\n"
        "2026-12-01,BOTH FILLED,100.00,50.00\n"
        "2026-12-01,BOTH EMPTY,,\n"
    )
    res = parse_statement_bytes(csv_text.encode("utf-8"), ".csv")
    assert [r["reason_code"] for r in res.rejected_rows] == [
        "BOTH_DEBIT_AND_CREDIT",
        "MISSING_AMOUNT",
    ]


def test_parse_rejects_xlsm_and_row_limit() -> None:
    with pytest.raises(StatementParseError) as exc_info:
        parse_statement_bytes(b"a,b\n", ".xlsm")
    assert exc_info.value.code == "UNSUPPORTED_FILE_TYPE"

    csv_text = "date,description,amount,type\n2026-12-01,A,10.00,dr\n2026-12-02,B,20.00,dr\n"
    with pytest.raises(StatementParseError) as limit_exc:
        parse_statement_bytes(csv_text.encode("utf-8"), ".csv", max_rows=1)
    assert limit_exc.value.code == "ROW_LIMIT_EXCEEDED"
