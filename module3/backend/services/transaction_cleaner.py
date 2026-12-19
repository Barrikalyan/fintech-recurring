"""
CSV parsing, validation, merchant name normalization, and sanitization service.
"""

import io
import re
from typing import Any, Dict, List, Optional, Set, Tuple
import pandas as pd

from config import DEFAULT_CURRENCY

REQUIRED_COLUMNS = {"transaction_id", "merchant", "amount", "date"}
OPTIONAL_COLUMNS = {"category", "payment_method", "description", "currency"}

# Noise tokens frequently appended by banks/payment gateways to merchant strings
_MERCHANT_NOISE_PATTERNS = [
    r"\*[A-Z0-9]+",
    r"#[A-Z0-9]+",
    r"\b(?:AUTOPAY|AUTO-PAY|AUTO\s*DEBIT|E-MANDATE|MANDATE|UPI|IMPS|NEFT|POS|PG)\b",
    r"\b(?:PVT\.?\s*LTD\.?|PRIVATE\s+LIMITED|LIMITED|LTD\.?|INC\.?|LLP)\b",
    r"\.(?:COM|IN|CO\.IN|NET|ORG)\b",
]

# Known canonical brand formatting for clean grouping across inconsistent casing
_KNOWN_BRANDS = {
    "netflix": "Netflix",
    "netflix india": "Netflix",
    "spotify": "Spotify",
    "spotify india": "Spotify",
    "google storage": "Google Storage",
    "google one": "Google Storage",
    "amazon prime": "Amazon Prime",
    "prime video": "Amazon Prime",
    "youtube premium": "YouTube Premium",
    "disney+ hotstar": "Disney+ Hotstar",
    "disney hotstar": "Disney+ Hotstar",
    "hotstar": "Disney+ Hotstar",
    "jiofiber": "JioFiber",
    "jio fiber": "JioFiber",
    "airtel broadband": "Airtel Broadband",
    "icloud": "Apple iCloud",
    "apple icloud": "Apple iCloud",
    "chatgpt plus": "ChatGPT Plus",
    "openai": "ChatGPT Plus",
    "swiggy one": "Swiggy One",
    "zomato gold": "Zomato Gold",
}

# Sensitive patterns (12-19 digit card/account numbers, CVV/PIN hints) to redact
_CARD_NUMBER_RE = re.compile(r"\b(?:\d[ -]*?){12,19}\b")
_SECRET_HINT_RE = re.compile(r"\b(?:cvv|pin|password|otp)\s*[:=]?\s*\S+", re.IGNORECASE)


def redact_sensitive_text(value: Optional[str]) -> Optional[str]:
    """Remove accidental card numbers or credential-like substrings."""
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() == "nan":
        return None
    text = _CARD_NUMBER_RE.sub("[REDACTED]", text)
    text = _SECRET_HINT_RE.sub("[REDACTED]", text)
    return text.strip() or None


def clean_merchant_name(raw_merchant: Any) -> str:
    """
    Normalize merchant strings so minor gateway suffixes or casing differences
    group reliably under one merchant name.
    """
    if raw_merchant is None:
        return ""
    text = str(raw_merchant).strip()
    if not text or text.lower() == "nan":
        return ""

    # Replace separators like underscores or slashes with spaces
    cleaned = re.sub(r"[_/|]+", " ", text)
    for pattern in _MERCHANT_NOISE_PATTERNS:
        cleaned = re.sub(pattern, " ", cleaned, flags=re.IGNORECASE)

    # Remove trailing hyphens/punctuation left after stripping noise
    cleaned = re.sub(r"[-:,]+$", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    if not cleaned:
        cleaned = re.sub(r"\s+", " ", text).strip()

    lowered = cleaned.lower()
    if lowered in _KNOWN_BRANDS:
        return _KNOWN_BRANDS[lowered]

    # Normalize casing if all-caps or all-lowercase
    if cleaned.isupper() or cleaned.islower():
        cleaned = cleaned.title()

    return cleaned


def parse_amount(raw_amount: Any) -> Tuple[Optional[float], Optional[str]]:
    """Parse currency strings (e.g. '₹1,299.00', 'INR 199') into a positive float."""
    if raw_amount is None or (isinstance(raw_amount, float) and pd.isna(raw_amount)):
        return None, "Amount is missing."

    text = str(raw_amount).strip()
    if not text or text.lower() in {"nan", "none", "null", "na", "n/a"}:
        return None, "Amount is missing."

    # Strip currency symbols, codes, commas, and spaces
    cleaned = re.sub(r"(?:₹|\$|€|£|INR|USD|EUR|GBP|Rs\.?|rs\.?|,|\s)", "", text, flags=re.IGNORECASE)
    try:
        value = float(cleaned)
    except ValueError:
        return None, f"Invalid numeric amount: '{raw_amount}'."

    if pd.isna(value) or value == float("inf") or value == float("-inf"):
        return None, f"Amount must be a finite number: '{raw_amount}'."
    if value <= 0:
        return None, f"Amount must be greater than zero: {value}."

    return round(value, 2), None


def parse_date(raw_date: Any) -> Tuple[Optional[str], Optional[str]]:
    """Safely parse date strings into ISO YYYY-MM-DD format."""
    if raw_date is None or (isinstance(raw_date, float) and pd.isna(raw_date)):
        return None, "Date is missing."

    text = str(raw_date).strip()
    if not text or text.lower() in {"nan", "none", "null", "na", "n/a", "nat"}:
        return None, "Date is missing."

    known_formats = [
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%d %b %Y",
        "%d %B %Y",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
    ]
    for fmt in known_formats:
        try:
            dt = pd.to_datetime(text, format=fmt, errors="raise")
            return dt.strftime("%Y-%m-%d"), None
        except (ValueError, TypeError):
            continue

    # Fallback parser for mixed valid date strings
    try:
        dt = pd.to_datetime(text, dayfirst=True, errors="raise")
        return dt.strftime("%Y-%m-%d"), None
    except (ValueError, TypeError):
        return None, f"Invalid or unrecognized date format: '{raw_date}'."


def _clean_optional_str(value: Any) -> Optional[str]:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "null"}:
        return None
    return redact_sensitive_text(text)


def parse_and_clean_csv(
    file_bytes: bytes,
    existing_transaction_ids: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """
    Validate CSV bytes, clean each row, detect duplicates against DB or within file,
    and return valid records alongside detailed row-level rejection errors.
    """
    if not file_bytes or not file_bytes.strip():
        raise ValueError("Uploaded CSV file is empty.")

    try:
        decoded = file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            decoded = file_bytes.decode("latin-1")
        except UnicodeDecodeError as exc:
            raise ValueError("Unable to decode file as UTF-8 or Latin-1 CSV.") from exc

    try:
        df = pd.read_csv(io.StringIO(decoded), dtype=str, keep_default_na=False)
    except Exception as exc:
        raise ValueError(f"Malformed CSV file: {exc}") from exc

    if df.empty and len(df.columns) == 0:
        raise ValueError("CSV file contains no columns or rows.")

    # Normalize column headers
    df.columns = [str(col).strip().lower().replace(" ", "_") for col in df.columns]
    missing_cols = sorted(REQUIRED_COLUMNS - set(df.columns))
    if missing_cols:
        raise ValueError(f"Missing required CSV column(s): {', '.join(missing_cols)}.")

    if len(df) == 0:
        raise ValueError("CSV file contains headers but no transaction rows.")

    existing_ids = set(existing_transaction_ids or set())
    seen_in_file: Set[str] = set()

    valid_rows: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    skipped_existing_count = 0

    for idx, row in df.iterrows():
        row_num = int(idx) + 2  # Account for 1-based indexing + header row
        raw_tx_id = str(row.get("transaction_id", "")).strip()
        if not raw_tx_id or raw_tx_id.lower() in {"nan", "none", "null"}:
            errors.append({
                "row_number": row_num,
                "transaction_id": None,
                "error": "Missing transaction_id.",
            })
            continue

        if raw_tx_id in existing_ids:
            skipped_existing_count += 1
            errors.append({
                "row_number": row_num,
                "transaction_id": raw_tx_id,
                "error": f"Transaction ID '{raw_tx_id}' already exists in database (skipped duplicate import).",
            })
            continue

        if raw_tx_id in seen_in_file:
            errors.append({
                "row_number": row_num,
                "transaction_id": raw_tx_id,
                "error": f"Duplicate transaction_id '{raw_tx_id}' within the same CSV file.",
            })
            continue

        raw_merchant = str(row.get("merchant", "")).strip()
        cleaned_merchant = clean_merchant_name(raw_merchant)
        if not cleaned_merchant:
            errors.append({
                "row_number": row_num,
                "transaction_id": raw_tx_id,
                "error": "Merchant name is missing or invalid.",
            })
            continue

        amount, amount_err = parse_amount(row.get("amount"))
        if amount_err is not None:
            errors.append({
                "row_number": row_num,
                "transaction_id": raw_tx_id,
                "error": amount_err,
            })
            continue

        iso_date, date_err = parse_date(row.get("date"))
        if date_err is not None:
            errors.append({
                "row_number": row_num,
                "transaction_id": raw_tx_id,
                "error": date_err,
            })
            continue

        currency_raw = _clean_optional_str(row.get("currency")) if "currency" in df.columns else None
        currency = currency_raw.upper()[:10] if currency_raw else DEFAULT_CURRENCY

        seen_in_file.add(raw_tx_id)
        valid_rows.append({
            "transaction_id": raw_tx_id,
            "merchant": cleaned_merchant,
            "raw_merchant": raw_merchant,
            "amount": amount,
            "currency": currency,
            "date": iso_date,
            "category": _clean_optional_str(row.get("category")) if "category" in df.columns else None,
            "payment_method": _clean_optional_str(row.get("payment_method")) if "payment_method" in df.columns else None,
            "description": _clean_optional_str(row.get("description")) if "description" in df.columns else None,
        })

    return {
        "total_rows": len(df),
        "valid_rows": valid_rows,
        "errors": errors,
        "imported_count": len(valid_rows),
        "rejected_count": len(errors) - skipped_existing_count,
        "skipped_existing_count": skipped_existing_count,
    }
