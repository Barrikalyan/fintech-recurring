from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
import hashlib
from typing import Any
from uuid import UUID

VALID_TRANSACTION_TYPES = frozenset({"DEBIT", "CREDIT"})


def normalize_description(description: str) -> str:
    """Trim, collapse internal whitespace, and uppercase a transaction description."""
    return " ".join(description.strip().split()).upper()


def format_amount(amount: Decimal | str | int) -> str:
    """Validate a positive non-float amount and format it to exactly two decimal places."""
    if isinstance(amount, float):
        raise TypeError("Float amounts are forbidden in financial calculations; pass Decimal or str.")
    try:
        dec = amount if isinstance(amount, Decimal) else Decimal(str(amount))
    except InvalidOperation as exc:
        raise ValueError("Invalid monetary amount.") from exc

    if dec <= Decimal("0"):
        raise ValueError("Transaction amount must be strictly positive.")

    quantized = dec.quantize(Decimal("0.01"))
    return f"{quantized:.2f}"


def generate_transaction_fingerprint(
    user_id: UUID | str,
    transaction_date: date,
    description: str,
    amount: Decimal | str | int,
    transaction_type: str,
    reference_id: str | None = None,
    occurrence_index: int = 1,
) -> str:
    """Compute a deterministic SHA-256 hex fingerprint for transaction deduplication.

    Format hashed:
        - When `reference_id` is provided:
            user_id | transaction_date (ISO) | REF | reference_id (trimmed)
          This guarantees that the same payment (same transaction/reference ID on the
          same date) is treated as one transaction across different slips even if statement
          descriptions vary slightly.
        - Otherwise (no `reference_id`):
            user_id | transaction_date (ISO) | normalized description | amount (2dp) | transaction_type | occurrence_index

    Known limitation:
        When statements do not provide `reference_id`, overlapping statement uploads can
        miscount `occurrence_index` on boundary days if two exports cover different subsets
        of the same day's identical transactions.
    """
    tx_type = transaction_type.strip().upper()
    if tx_type not in VALID_TRANSACTION_TYPES:
        raise ValueError(f"Invalid transaction_type: expected one of {sorted(VALID_TRANSACTION_TYPES)}.")

    norm_desc = normalize_description(description)
    formatted_amount = format_amount(amount)

    cleaned_ref = reference_id.strip() if reference_id is not None else ""
    if cleaned_ref:
        payload = "|".join(
            [
                str(user_id),
                transaction_date.isoformat(),
                "REF",
                cleaned_ref,
            ]
        )
    else:
        if occurrence_index < 1:
            raise ValueError("occurrence_index must be >= 1.")
        payload = "|".join(
            [
                str(user_id),
                transaction_date.isoformat(),
                norm_desc,
                formatted_amount,
                tx_type,
                str(occurrence_index),
            ]
        )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def assign_occurrence_indexes(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Assign 1-based per-statement occurrence indexes to parsed rows without mutating inputs.

    Rows sharing `(transaction_date, normalized_description, amount_2dp, transaction_type)`
    without a `reference_id` receive incrementing `occurrence_index` values starting at 1.
    """
    counts: dict[tuple[str, str, str, str], int] = defaultdict(int)
    result: list[dict[str, Any]] = []

    for row in rows:
        item = dict(row)
        tx_date: date = item["transaction_date"]
        norm_desc = normalize_description(item["description"])
        formatted_amount = format_amount(item["amount"])
        tx_type = item["transaction_type"].strip().upper()
        ref = item.get("reference_id")
        has_ref = bool(ref and str(ref).strip())

        if has_ref:
            item["occurrence_index"] = 1
        else:
            key = (tx_date.isoformat(), norm_desc, formatted_amount, tx_type)
            counts[key] += 1
            item["occurrence_index"] = counts[key]

        result.append(item)

    return result
