"""Transaction CSV validation, cleaning, normalization, and deduplication service.

Uses Pandas with string preservation so bank narrations, leading zeros in
transaction references, and malformed cells are never silently coerced.
Separates debits, credits/refunds, duplicates, and invalid rows cleanly.
"""

from __future__ import annotations

import io
import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from config.settings import settings
from services.merchant_normalizer import MerchantNormalizer


# Flexible header alias mapping so diverse bank CSV formats work seamlessly
COLUMN_ALIASES: Dict[str, Tuple[str, ...]] = {
    "date": (
        "transaction_date",
        "date",
        "txn_date",
        "txndate",
        "value_date",
        "posting_date",
        "trans_date",
    ),
    "description": (
        "transaction_description",
        "description",
        "narration",
        "merchant",
        "particulars",
        "details",
        "txn_description",
    ),
    "amount": (
        "transaction_amount",
        "amount",
        "txn_amount",
        "value",
        "amt",
    ),
    "type": (
        "transaction_type",
        "type",
        "txn_type",
        "dr_cr",
        "debit_credit",
        "cr_dr",
    ),
    "reference": (
        "transaction_reference",
        "reference",
        "ref_no",
        "ref",
        "reference_id",
        "utr",
        "txn_ref",
        "transaction_id",
        "txn_id",
    ),
    "currency": (
        "currency",
        "curr",
        "ccy",
    ),
}

REQUIRED_LOGICAL_COLUMNS = ("date", "description", "amount", "type")

DATE_FORMATS: Tuple[str, ...] = (
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%Y/%m/%d",
    "%d %b %Y",
    "%d-%b-%Y",
    "%d %B %Y",
    "%d-%B-%Y",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%d-%m-%Y %H:%M:%S",
    "%d/%m/%Y %H:%M:%S",
)

DEBIT_VALUES = {"debit", "dr", "d", "withdrawal", "withdraw", "paid", "out", "debit card", "autopay"}
CREDIT_VALUES = {"credit", "cr", "c", "deposit", "received", "in", "refund", "reversal", "cashback"}

REFUND_KEYWORDS_PATTERN = re.compile(
    r"\b(?:REFUND|REFUNDED|REVERSAL|REVERSED|CHARGEBACK|CASHBACK|RETURNED|REV)\b",
    re.IGNORECASE,
)

AMOUNT_CLEAN_PATTERN = re.compile(r"(?:INR|RS\.?|USD|EUR|GBP|₹|\$|€|£|,|\s)+", re.IGNORECASE)


class TransactionValidationError(ValueError):
    """Raised when the uploaded CSV file itself fails structural validation."""


@dataclass
class ProcessedTransaction:
    """Cleaned, validated transaction preserving original uploaded fields."""

    row_number: int
    transaction_date: str  # ISO YYYY-MM-DD
    description: str  # original description preserved
    amount: float
    transaction_type: str  # "debit" | "credit"
    transaction_reference: Optional[str]
    currency: str
    # Normalization fields
    cleaned_description: str
    normalized_merchant: str
    merchant_category: str
    merchant_confidence: float
    merchant_match_method: str
    is_known_merchant: bool
    # Classification flags
    is_duplicate: bool = False
    is_refund: bool = False
    eligible_for_detection: bool = False
    exclusion_reason: Optional[str] = None
    # Preserved raw values from CSV
    original_data: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "row_number": self.row_number,
            "transaction_date": self.transaction_date,
            "description": self.description,
            "amount": self.amount,
            "transaction_type": self.transaction_type,
            "transaction_reference": self.transaction_reference,
            "currency": self.currency,
            "cleaned_description": self.cleaned_description,
            "normalized_merchant": self.normalized_merchant,
            "merchant_category": self.merchant_category,
            "merchant_confidence": self.merchant_confidence,
            "merchant_match_method": self.merchant_match_method,
            "is_known_merchant": self.is_known_merchant,
            "is_duplicate": self.is_duplicate,
            "is_refund": self.is_refund,
            "eligible_for_detection": self.eligible_for_detection,
            "exclusion_reason": self.exclusion_reason,
            "original_data": self.original_data,
        }


@dataclass
class InvalidTransactionRecord:
    """Represents a CSV row rejected during validation."""

    row_number: int
    raw_data: Dict[str, Any]
    errors: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "row_number": self.row_number,
            "raw_data": self.raw_data,
            "errors": self.errors,
        }


@dataclass
class TransactionProcessingResult:
    """Aggregate result returned by TransactionProcessor."""

    filename: str
    total_rows: int
    valid_count: int
    invalid_count: int
    duplicate_count: int
    credit_count: int
    refund_count: int
    debit_count: int  # clean, non-duplicate, non-refund debits eligible for detection
    total_debit_rows: int
    columns_mapped: Dict[str, str]
    transactions: List[ProcessedTransaction]
    invalid_records: List[InvalidTransactionRecord]
    warnings: List[str] = field(default_factory=list)

    @property
    def clean_debit_transactions(self) -> List[ProcessedTransaction]:
        return [t for t in self.transactions if t.eligible_for_detection]

    @property
    def credit_and_refund_transactions(self) -> List[ProcessedTransaction]:
        return [t for t in self.transactions if t.transaction_type == "credit" or t.is_refund]

    @property
    def duplicate_transactions(self) -> List[ProcessedTransaction]:
        return [t for t in self.transactions if t.is_duplicate]


def _normalize_header(header: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", header.strip().lower()).strip("_")


def parse_date_value(raw_date: str) -> date:
    """Parse common date strings strictly without silently swapping invalid dates."""
    cleaned = raw_date.strip()
    if not cleaned:
        raise ValueError("Missing transaction date.")

    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue

    raise ValueError(f"Invalid or unsupported date format: '{cleaned}'.")


def parse_amount_value(raw_amount: str) -> float:
    """Parse currency-formatted numeric amounts and ensure strictly positive finite value."""
    cleaned = raw_amount.strip()
    if not cleaned:
        raise ValueError("Missing transaction amount.")

    # Reject explicit negative sign before cleaning
    if cleaned.startswith("-") or (cleaned.startswith("(") and cleaned.endswith(")")):
        raise ValueError(f"Transaction amount must be positive: '{cleaned}'.")

    numeric_str = AMOUNT_CLEAN_PATTERN.sub("", cleaned)
    if not numeric_str:
        raise ValueError(f"Invalid transaction amount: '{cleaned}'.")

    try:
        value = float(numeric_str)
    except ValueError as exc:
        raise ValueError(f"Non-numeric transaction amount: '{cleaned}'.") from exc

    if math.isnan(value) or math.isinf(value):
        raise ValueError(f"Transaction amount must be a finite number: '{cleaned}'.")

    if value <= 0:
        raise ValueError(f"Transaction amount must be greater than zero: '{cleaned}'.")

    return round(value, 2)


def parse_transaction_type(raw_type: str) -> str:
    """Normalize transaction type strictly to 'debit' or 'credit'."""
    cleaned = raw_type.strip().lower()
    if not cleaned:
        raise ValueError("Missing transaction type.")

    if cleaned in DEBIT_VALUES:
        return "debit"
    if cleaned in CREDIT_VALUES:
        return "credit"

    raise ValueError(
        f"Invalid transaction type: '{raw_type.strip()}'. Expected debit/credit (or dr/cr)."
    )


def is_refund_description(description: str, raw_type: str = "") -> bool:
    """Identify refund/reversal/chargeback entries so they are never treated as debits."""
    if raw_type.strip().lower() in {"refund", "reversal", "cashback"}:
        return True
    return bool(REFUND_KEYWORDS_PATTERN.search(description))


class TransactionProcessor:
    """Validates, cleans, deduplicates, separates debits/credits, and normalizes merchants."""

    def __init__(self, merchant_normalizer: Optional[MerchantNormalizer] = None) -> None:
        self.merchant_normalizer = merchant_normalizer or MerchantNormalizer()

    def map_columns(self, columns: List[str]) -> Dict[str, str]:
        """Map raw CSV headers to logical column names and validate required columns."""
        normalized_to_raw: Dict[str, str] = {}
        for col in columns:
            norm = _normalize_header(str(col))
            if norm not in normalized_to_raw:
                normalized_to_raw[norm] = str(col)

        mapped: Dict[str, str] = {}
        for logical, aliases in COLUMN_ALIASES.items():
            for alias in aliases:
                if alias in normalized_to_raw:
                    mapped[logical] = normalized_to_raw[alias]
                    break

        missing = [req for req in REQUIRED_LOGICAL_COLUMNS if req not in mapped]
        if missing:
            raise TransactionValidationError(
                f"Missing required CSV column(s): {', '.join(missing)}. "
                "Required fields are: transaction_date, transaction_description, "
                "transaction_amount, transaction_type."
            )
        return mapped

    def decode_csv_bytes(self, content: bytes) -> str:
        """Decode CSV bytes safely while rejecting empty or binary files."""
        if not content or not content.strip():
            raise TransactionValidationError("Uploaded CSV file is empty.")

        if len(content) > settings.max_upload_size_bytes:
            limit_mb = settings.max_upload_size_bytes / (1024 * 1024)
            raise TransactionValidationError(
                f"Uploaded file exceeds maximum allowed size of {limit_mb:.1f} MB."
            )

        # Reject obvious binary payloads (e.g. PNG/PDF renamed to .csv)
        if b"\x00" in content[:4096]:
            raise TransactionValidationError(
                "Uploaded file appears to be binary rather than a valid text CSV."
            )

        for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                return content.decode(encoding)
            except UnicodeDecodeError:
                continue

        raise TransactionValidationError("Unable to decode CSV file as valid text.")

    def process_csv_bytes(
        self,
        content: bytes,
        filename: str = "upload.csv",
    ) -> TransactionProcessingResult:
        """Process raw CSV file bytes end-to-end."""
        text = self.decode_csv_bytes(content)
        return self.process_csv_text(text, filename=filename)

    def process_csv_text(
        self,
        csv_text: str,
        filename: str = "upload.csv",
    ) -> TransactionProcessingResult:
        """Parse and process CSV text using Pandas."""
        try:
            df = pd.read_csv(
                io.StringIO(csv_text),
                dtype=str,
                keep_default_na=False,
                skip_blank_lines=False,
            )
        except Exception as exc:
            raise TransactionValidationError(f"Malformed CSV file: {exc}") from exc

        if df.empty and len(df.columns) == 0:
            raise TransactionValidationError("Uploaded CSV contains no headers or rows.")

        columns_mapped = self.map_columns(list(df.columns))

        raw_valid_rows: List[Dict[str, Any]] = []
        invalid_records: List[InvalidTransactionRecord] = []
        warnings: List[str] = []

        total_rows = 0
        for idx, row in df.iterrows():
            raw_dict = {str(k): str(v) for k, v in row.to_dict().items()}
            # Skip completely blank trailing lines silently without failing
            if all(not val.strip() for val in raw_dict.values()):
                continue

            total_rows += 1
            row_number = int(idx) + 2  # 1-indexed spreadsheet line number (header = row 1)
            row_errors: List[str] = []

            raw_date = raw_dict.get(columns_mapped["date"], "")
            raw_desc = raw_dict.get(columns_mapped["description"], "")
            raw_amount = raw_dict.get(columns_mapped["amount"], "")
            raw_type = raw_dict.get(columns_mapped["type"], "")
            raw_ref = (
                raw_dict.get(columns_mapped["reference"], "").strip()
                if "reference" in columns_mapped
                else ""
            )
            raw_curr = (
                raw_dict.get(columns_mapped["currency"], "").strip().upper()
                if "currency" in columns_mapped
                else settings.default_currency
            )

            parsed_date: Optional[date] = None
            parsed_amount: Optional[float] = None
            parsed_type: Optional[str] = None
            cleaned_desc_raw = raw_desc.strip()

            try:
                parsed_date = parse_date_value(raw_date)
            except ValueError as exc:
                row_errors.append(str(exc))

            if not cleaned_desc_raw:
                row_errors.append("Missing transaction description.")

            try:
                parsed_amount = parse_amount_value(raw_amount)
            except ValueError as exc:
                row_errors.append(str(exc))

            try:
                parsed_type = parse_transaction_type(raw_type)
            except ValueError as exc:
                row_errors.append(str(exc))

            if row_errors:
                invalid_records.append(
                    InvalidTransactionRecord(
                        row_number=row_number,
                        raw_data=raw_dict,
                        errors=row_errors,
                    )
                )
                continue

            refund_flag = is_refund_description(cleaned_desc_raw, raw_type)

            raw_valid_rows.append(
                {
                    "row_number": row_number,
                    "transaction_date": parsed_date.isoformat(),
                    "description": cleaned_desc_raw,
                    "amount": parsed_amount,
                    "transaction_type": parsed_type,
                    "transaction_reference": raw_ref if raw_ref else None,
                    "currency": raw_curr if raw_curr else settings.default_currency,
                    "is_refund": refund_flag,
                    "original_data": raw_dict,
                }
            )

        if total_rows == 0:
            raise TransactionValidationError("Uploaded CSV contains headers only and no transaction rows.")

        # Batch normalize merchant descriptions (handles unknown clustering safely)
        descriptions = [r["description"] for r in raw_valid_rows]
        normalized_list = self.merchant_normalizer.normalize_batch(descriptions) if descriptions else []

        # Duplicate detection: exact match on (date, raw_desc_upper, amount_2dp, ref_upper).
        # Different non-empty transaction references on the same day are preserved as legitimate payments.
        seen_keys: set[Tuple[str, str, str, str]] = set()
        transactions: List[ProcessedTransaction] = []

        duplicate_count = 0
        credit_count = 0
        refund_count = 0
        total_debit_rows = 0
        eligible_debit_count = 0

        for row_info, norm in zip(raw_valid_rows, normalized_list):
            desc_key = re.sub(r"\s+", " ", row_info["description"].upper()).strip()
            ref_key = (row_info["transaction_reference"] or "").upper().strip()
            amount_key = f"{row_info['amount']:.2f}"
            dup_key = (
                row_info["transaction_date"],
                desc_key,
                amount_key,
                ref_key,
            )

            is_dup = dup_key in seen_keys
            if not is_dup:
                seen_keys.add(dup_key)

            is_refund = bool(row_info["is_refund"])
            txn_type = row_info["transaction_type"]

            exclusion_reason: Optional[str] = None
            eligible = False

            if is_dup:
                duplicate_count += 1
                exclusion_reason = "exact_duplicate"
            elif txn_type == "credit":
                exclusion_reason = "refund_credit" if is_refund else "credit_transaction"
            elif is_refund:
                exclusion_reason = "refund_or_reversal"
            else:
                eligible = True

            if txn_type == "credit":
                credit_count += 1
            else:
                total_debit_rows += 1

            if is_refund:
                refund_count += 1

            if eligible:
                eligible_debit_count += 1

            transactions.append(
                ProcessedTransaction(
                    row_number=row_info["row_number"],
                    transaction_date=row_info["transaction_date"],
                    description=row_info["description"],
                    amount=row_info["amount"],
                    transaction_type=txn_type,
                    transaction_reference=row_info["transaction_reference"],
                    currency=row_info["currency"],
                    cleaned_description=norm.cleaned_description,
                    normalized_merchant=norm.normalized_name,
                    merchant_category=norm.category,
                    merchant_confidence=norm.confidence_score,
                    merchant_match_method=norm.match_method,
                    is_known_merchant=norm.is_known_merchant,
                    is_duplicate=is_dup,
                    is_refund=is_refund,
                    eligible_for_detection=eligible,
                    exclusion_reason=exclusion_reason,
                    original_data=row_info["original_data"],
                )
            )

        if invalid_records:
            warnings.append(
                f"{len(invalid_records)} invalid record(s) were rejected and listed in invalid_records."
            )
        if duplicate_count:
            warnings.append(
                f"{duplicate_count} exact duplicate transaction(s) detected and excluded from recurring detection."
            )
        if refund_count:
            warnings.append(
                f"{refund_count} refund/reversal transaction(s) detected and excluded from subscription debits."
            )

        return TransactionProcessingResult(
            filename=filename,
            total_rows=total_rows,
            valid_count=len(transactions),
            invalid_count=len(invalid_records),
            duplicate_count=duplicate_count,
            credit_count=credit_count,
            refund_count=refund_count,
            debit_count=eligible_debit_count,
            total_debit_rows=total_debit_rows,
            columns_mapped=columns_mapped,
            transactions=transactions,
            invalid_records=invalid_records,
            warnings=warnings,
        )
