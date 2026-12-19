from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import csv
import io
import re
from typing import Any
import zipfile

from openpyxl import load_workbook
import pandas as pd

_HEADER_ALIASES: dict[str, str] = {
    # date
    "transactiondate": "date",
    "date": "date",
    "txndate": "date",
    "valuedate": "date",
    "postingdate": "date",
    # description
    "transactiondescription": "description",
    "description": "description",
    "narration": "description",
    "particulars": "description",
    "remarks": "description",
    # amount
    "transactionamount": "amount",
    "amount": "amount",
    # type
    "transactiontype": "type",
    "type": "type",
    "drcr": "type",
    # debit
    "debit": "debit",
    "withdrawal": "debit",
    "withdrawals": "debit",
    "debitamount": "debit",
    # credit
    "credit": "credit",
    "deposit": "credit",
    "deposits": "credit",
    "creditamount": "credit",
    # reference
    "transactionreference": "reference",
    "referenceid": "reference",
    "reference": "reference",
    "refno": "reference",
    "utr": "reference",
    "chqrefno": "reference",
    # currency
    "currency": "currency",
}

_TYPE_VALUES: dict[str, str] = {
    "debit": "DEBIT",
    "dr": "DEBIT",
    "d": "DEBIT",
    "credit": "CREDIT",
    "cr": "CREDIT",
    "c": "CREDIT",
}

# Explicit date formats: ISO first, then explicit day-first (India) formats.
# Ambiguous dates such as 05/06/2026 are always treated as DD/MM/YYYY (5 June 2026).
_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%d %b %Y",
    "%d-%b-%Y",
)

_MIN_DATE = date(2000, 1, 1)
_CURRENCY_STRIP_RE = re.compile(r"(?:INR|RS\.?|₹)", re.IGNORECASE)
_FOOTER_KEYWORDS = (
    "total",
    "grand total",
    "opening balance",
    "closing balance",
    "balance brought",
    "balance carried",
    "end of statement",
    "statement summary",
)


class StatementParseError(Exception):
    """Raised when a statement file is unreadable, unsupported, or lacks valid headers."""

    def __init__(self, detail: str, code: str = "INVALID_STATEMENT") -> None:
        self.detail = detail
        self.code = code
        super().__init__(detail)


@dataclass(slots=True)
class ParsedStatementRow:
    row_number: int
    transaction_date: date
    description: str
    amount: Decimal
    transaction_type: str
    reference_id: str | None


@dataclass(slots=True)
class ParsedStatementResult:
    valid_rows: list[ParsedStatementRow]
    rejected_rows: list[dict[str, Any]]
    total_rows: int


def _normalize_header(raw_header: str) -> str:
    return re.sub(r"[^a-z0-9]", "", raw_header.strip().lower())


def _decode_csv_bytes(file_bytes: bytes) -> str:
    if b"\x00" in file_bytes:
        raise StatementParseError("CSV file appears to contain binary data.", code="INVALID_CSV")
    try:
        return file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return file_bytes.decode("latin-1")
        except UnicodeDecodeError as exc:
            raise StatementParseError("Unable to decode CSV text.", code="INVALID_CSV") from exc


def _detect_csv_delimiter(text: str) -> str:
    sample_lines = [line for line in text.splitlines()[:30] if line.strip()]
    counts = {
        delim: sum(line.count(delim) for line in sample_lines)
        for delim in (",", ";", "\t")
    }
    best_delim, best_count = max(counts.items(), key=lambda item: item[1])
    return best_delim if best_count > 0 else ","


def _read_csv_rows(file_bytes: bytes) -> list[list[str]]:
    text = _decode_csv_bytes(file_bytes)
    if not text.strip():
        raise StatementParseError("Uploaded CSV file is empty.", code="EMPTY_FILE")

    delimiter = _detect_csv_delimiter(text)
    try:
        prelim_rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
        max_cols = max((len(r) for r in prelim_rows), default=1)
        df = pd.read_csv(
            io.StringIO(text),
            sep=delimiter,
            header=None,
            names=list(range(max_cols)),
            dtype=str,
            keep_default_na=False,
            skip_blank_lines=False,
            engine="python",
        )
    except Exception as exc:
        raise StatementParseError("Unable to parse CSV structure.", code="INVALID_CSV") from exc

    return [[str(cell) for cell in row] for row in df.values.tolist()]


def _cell_to_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _read_xlsx_rows(file_bytes: bytes) -> list[list[str]]:
    if not zipfile.is_zipfile(io.BytesIO(file_bytes)):
        raise StatementParseError("Uploaded file is not a valid XLSX archive.", code="INVALID_XLSX")

    wb = None
    try:
        wb = load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
        if not wb.worksheets:
            raise StatementParseError("XLSX workbook contains no worksheets.", code="EMPTY_FILE")
        sheet = wb.worksheets[0]
        rows = [[_cell_to_str(cell) for cell in row] for row in sheet.iter_rows(values_only=True)]
        return rows
    except StatementParseError:
        raise
    except Exception as exc:
        raise StatementParseError("Unable to read XLSX workbook.", code="INVALID_XLSX") from exc
    finally:
        if wb is not None:
            wb.close()


def _detect_header(rows: list[list[str]]) -> tuple[int, dict[str, int]]:
    for idx, row in enumerate(rows[:30]):
        col_map: dict[str, int] = {}
        for col_idx, raw_cell in enumerate(row):
            norm = _normalize_header(raw_cell)
            canonical = _HEADER_ALIASES.get(norm)
            if canonical and canonical not in col_map:
                col_map[canonical] = col_idx

        has_date = "date" in col_map
        has_desc = "description" in col_map
        has_amount_layout = "amount" in col_map or ("debit" in col_map and "credit" in col_map)
        if has_date and has_desc and has_amount_layout:
            return idx, col_map

    raise StatementParseError(
        "Could not detect required statement headers (date, description, and amount or debit/credit) in the first 30 rows.",
        code="MISSING_HEADERS",
    )


def _parse_date(raw_date: str) -> date | None:
    cleaned = raw_date.strip()
    if not cleaned:
        return None

    # Handle timestamps like '2026-12-05 00:00:00' from spreadsheets
    if " " in cleaned and re.match(r"^\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}", cleaned):
        cleaned = cleaned.split(" ", 1)[0]

    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def _parse_decimal(raw_val: str) -> tuple[Decimal | None, str | None]:
    cleaned = _CURRENCY_STRIP_RE.sub("", raw_val).replace(",", "").strip()
    if not cleaned:
        return None, None
    try:
        dec = Decimal(cleaned)
    except InvalidOperation:
        return None, "INVALID_AMOUNT"

    if not dec.is_finite():
        return None, "INVALID_AMOUNT"
    if dec == Decimal("0"):
        return None, "ZERO_AMOUNT"
    if dec.quantize(Decimal("0.01")) != dec:
        return None, "INVALID_PRECISION"

    return dec, None


def _is_obvious_footer_row(row: list[str], raw_date: str) -> bool:
    if raw_date.strip():
        return False
    joined = " ".join(cell.strip().lower() for cell in row if cell.strip())
    if not joined:
        return True
    return any(keyword in joined for keyword in _FOOTER_KEYWORDS)


def parse_statement_bytes(
    file_bytes: bytes,
    ext: str,
    *,
    max_rows: int = 20000,
) -> ParsedStatementResult:
    """Parse CSV or XLSX statement bytes into normalized rows and structured rejections."""
    normalized_ext = ext.strip().lower()
    if normalized_ext == ".csv":
        raw_rows = _read_csv_rows(file_bytes)
    elif normalized_ext == ".xlsx":
        raw_rows = _read_xlsx_rows(file_bytes)
    else:
        raise StatementParseError(
            "Unsupported file extension. Only .csv and .xlsx files are accepted.",
            code="UNSUPPORTED_FILE_TYPE",
        )

    header_idx, col_map = _detect_header(raw_rows)
    data_rows = raw_rows[header_idx + 1 :]

    non_blank_count = sum(1 for row in data_rows if any(cell.strip() for cell in row))
    if non_blank_count > max_rows:
        raise StatementParseError(
            f"Statement exceeds maximum allowed row limit ({max_rows}).",
            code="ROW_LIMIT_EXCEEDED",
        )

    today = date.today()
    max_allowed_date = today + timedelta(days=1)

    valid_rows: list[ParsedStatementRow] = []
    rejected_rows: list[dict[str, Any]] = []

    def _cell(row_cells: list[str], field: str) -> str:
        c_idx = col_map.get(field)
        if c_idx is None or c_idx >= len(row_cells):
            return ""
        return row_cells[c_idx]

    for offset, row in enumerate(data_rows):
        row_number = header_idx + 2 + offset
        if all(not cell.strip() for cell in row):
            continue

        raw_date = _cell(row, "date")
        if _is_obvious_footer_row(row, raw_date):
            continue

        # 1. Currency validation
        if "currency" in col_map:
            raw_ccy = _cell(row, "currency").strip().upper()
            if raw_ccy and raw_ccy != "INR":
                rejected_rows.append(
                    {
                        "row_number": row_number,
                        "reason_code": "UNSUPPORTED_CURRENCY",
                        "reason": "Only INR transactions are supported.",
                    }
                )
                continue

        # 2. Date validation
        if not raw_date.strip():
            rejected_rows.append(
                {
                    "row_number": row_number,
                    "reason_code": "MISSING_DATE",
                    "reason": "Transaction date is missing.",
                }
            )
            continue

        parsed_date = _parse_date(raw_date)
        if parsed_date is None:
            rejected_rows.append(
                {
                    "row_number": row_number,
                    "reason_code": "INVALID_DATE",
                    "reason": "Date format is invalid (expected YYYY-MM-DD or DD-MM-YYYY).",
                }
            )
            continue

        if parsed_date < _MIN_DATE or parsed_date > max_allowed_date:
            rejected_rows.append(
                {
                    "row_number": row_number,
                    "reason_code": "DATE_OUT_OF_RANGE",
                    "reason": "Transaction date must be between 2000-01-01 and tomorrow.",
                }
            )
            continue

        # 3. Description validation (raw description preserved verbatim)
        raw_desc = _cell(row, "description")
        if not raw_desc.strip():
            rejected_rows.append(
                {
                    "row_number": row_number,
                    "reason_code": "MISSING_DESCRIPTION",
                    "reason": "Transaction description is missing.",
                }
            )
            continue

        # 4. Amount + direction validation
        amount_val: Decimal | None = None
        tx_type: str | None = None
        rejection: tuple[str, str] | None = None

        if "debit" in col_map and "credit" in col_map and "amount" not in col_map:
            raw_debit = _cell(row, "debit")
            raw_credit = _cell(row, "credit")
            debit_dec, debit_err = _parse_decimal(raw_debit)
            credit_dec, credit_err = _parse_decimal(raw_credit)

            if debit_err:
                rejection = (debit_err, "Invalid debit amount.")
            elif credit_err:
                rejection = (credit_err, "Invalid credit amount.")
            elif debit_dec is not None and credit_dec is not None:
                rejection = ("BOTH_DEBIT_AND_CREDIT", "Both debit and credit columns are populated.")
            elif debit_dec is None and credit_dec is None:
                rejection = ("MISSING_AMOUNT", "Both debit and credit columns are empty.")
            elif debit_dec is not None:
                if debit_dec < 0:
                    rejection = ("NEGATIVE_AMOUNT", "Debit amount must be positive.")
                else:
                    amount_val = debit_dec
                    tx_type = "DEBIT"
            elif credit_dec is not None:
                if credit_dec < 0:
                    rejection = ("NEGATIVE_AMOUNT", "Credit amount must be positive.")
                else:
                    amount_val = credit_dec
                    tx_type = "CREDIT"
        elif "amount" in col_map:
            raw_amount = _cell(row, "amount")
            amt_dec, amt_err = _parse_decimal(raw_amount)
            if amt_err:
                rejection = (amt_err, "Transaction amount is invalid or zero.")
            elif amt_dec is None:
                rejection = ("MISSING_AMOUNT", "Transaction amount is missing.")
            elif "type" in col_map:
                raw_type = _cell(row, "type").strip().lower()
                mapped_type = _TYPE_VALUES.get(raw_type)
                if not raw_type:
                    rejection = ("MISSING_TYPE", "Transaction type is missing.")
                elif mapped_type is None:
                    rejection = ("INVALID_TYPE", "Transaction type must be DEBIT/DR or CREDIT/CR.")
                elif amt_dec < 0:
                    rejection = (
                        "CONFLICTING_SIGN_AND_TYPE",
                        "Negative amount cannot be combined with a type column.",
                    )
                else:
                    amount_val = amt_dec
                    tx_type = mapped_type
            else:
                # Single signed amount column without a type column
                if amt_dec < 0:
                    amount_val = abs(amt_dec)
                    tx_type = "DEBIT"
                else:
                    amount_val = amt_dec
                    tx_type = "CREDIT"

        if rejection is not None or amount_val is None or tx_type is None:
            code, reason = rejection or ("INVALID_AMOUNT", "Invalid transaction amount.")
            rejected_rows.append(
                {"row_number": row_number, "reason_code": code, "reason": reason}
            )
            continue

        raw_ref = _cell(row, "reference").strip()
        reference_id = raw_ref[:100] if raw_ref else None

        valid_rows.append(
            ParsedStatementRow(
                row_number=row_number,
                transaction_date=parsed_date,
                description=raw_desc.strip(),
                amount=amount_val.quantize(Decimal("0.01")),
                transaction_type=tx_type,
                reference_id=reference_id,
            )
        )

    total_rows = len(valid_rows) + len(rejected_rows)
    return ParsedStatementResult(
        valid_rows=valid_rows,
        rejected_rows=rejected_rows,
        total_rows=total_rows,
    )
