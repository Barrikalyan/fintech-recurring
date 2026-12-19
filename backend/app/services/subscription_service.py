"""Adapter bridging Module 1 PostgreSQL transactions with Module 2's SubscriptionDetector."""

from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.transaction import TransactionUpload
from app.schemas.subscription import DetectionRequestOptions
from app.services.transaction_service import get_user_transactions

_DETECTION_MODULE_DIR = Path(__file__).resolve().parents[3] / "smart-subscription-detection"
if str(_DETECTION_MODULE_DIR) not in sys.path:
    sys.path.append(str(_DETECTION_MODULE_DIR))

from services.merchant_normalizer import MerchantNormalizer  # noqa: E402
from services.subscription_detector import SubscriptionDetector  # noqa: E402
from services.transaction_processor import REFUND_KEYWORDS_PATTERN  # noqa: E402


def _empty_summary() -> dict[str, Any]:
    return {
        "currency": "INR",
        "counts": {
            "total_merchant_groups": 0,
            "recurring_candidates": 0,
            "confirmed_recurring": 0,
            "possible_recurring": 0,
            "not_confirmed": 0,
            "insufficient_evidence": 0,
        },
        "estimates": {
            "estimated_monthly_recurring_expense": 0.0,
            "estimated_annual_recurring_expense": 0.0,
            "estimated_confirmed_monthly_expense": 0.0,
            "estimated_possible_monthly_expense": 0.0,
        },
        "actual_historical_expenditure": {
            "actual_recurring_spend": 0.0,
            "actual_total_eligible_debit_spend": 0.0,
            "actual_non_recurring_spend": 0.0,
        },
        "merchant_wise_expenditure": [],
        "monthly_subscription_breakdown": [],
        "potential_cost_changes": [],
        "assumptions": [
            "Upload a bank or card statement to run recurring subscription detection."
        ],
    }


def _build_upload_labels(db: Session, user_id: UUID) -> dict[UUID, str]:
    rows = db.execute(
        select(TransactionUpload.id, TransactionUpload.original_filename).where(
            TransactionUpload.user_id == user_id
        )
    ).all()
    raw_names: dict[UUID, str] = {}
    name_counts: dict[str, int] = defaultdict(int)
    for uid, fname in rows:
        label = (fname or str(uid)[:8]).strip()
        raw_names[uid] = label
        name_counts[label] += 1

    labels: dict[UUID, str] = {}
    for uid, label in raw_names.items():
        if name_counts[label] > 1:
            labels[uid] = f"{label} · {str(uid)[:6]}"
        else:
            labels[uid] = label
    return labels


def run_user_subscription_detection(
    db: Session,
    user_id: UUID,
    options: DetectionRequestOptions | None = None,
    upload_id: UUID | None = None,
) -> dict[str, Any]:
    """Run Module 2's recurring detection engine over a single user's Neon transactions."""
    user_txns = get_user_transactions(db, user_id=user_id)
    if upload_id is not None:
        user_txns = [tx for tx in user_txns if tx.upload_id == upload_id]
    now_iso = datetime.now(timezone.utc).isoformat()

    if not user_txns:
        return {
            "detected_at": now_iso,
            "total_merchant_groups": 0,
            "recurring_candidates_count": 0,
            "confirmed_recurring_count": 0,
            "subscriptions": [],
            "summary": _empty_summary(),
            "mapped_transactions": [],
        }

    normalizer = MerchantNormalizer(
        alias_threshold=options.alias_threshold if options else None,
        similarity_threshold=options.similarity_threshold if options else None,
    )
    normalized_merchants = normalizer.normalize_batch([tx.description for tx in user_txns])

    mapped_txns: list[dict[str, Any]] = []
    row_upload_ids: dict[int, UUID] = {}
    for idx, (tx, norm) in enumerate(zip(user_txns, normalized_merchants), start=1):
        row_upload_ids[idx] = tx.upload_id
        is_debit = tx.transaction_type == "DEBIT"
        is_refund = bool(REFUND_KEYWORDS_PATTERN.search(tx.description))
        eligible = is_debit and not is_refund

        exclusion_reason: str | None = None
        if not is_debit:
            exclusion_reason = "credit_transaction"
        elif is_refund:
            exclusion_reason = "refund_credit"

        mapped_txns.append(
            {
                "row_number": idx,
                "transaction_date": tx.transaction_date.isoformat(),
                "description": tx.description,
                "amount": float(tx.amount),
                "transaction_type": tx.transaction_type.lower(),
                "transaction_reference": tx.reference_id,
                "currency": "INR",
                "cleaned_description": norm.cleaned_description,
                "normalized_merchant": norm.normalized_name,
                "merchant_category": norm.category,
                "merchant_confidence": norm.confidence_score,
                "merchant_match_method": norm.match_method,
                "is_known_merchant": norm.is_known_merchant,
                "is_duplicate": False,
                "is_refund": is_refund,
                "eligible_for_detection": eligible,
                "exclusion_reason": exclusion_reason,
            }
        )

    detector = SubscriptionDetector(
        min_consistency_ratio=options.min_interval_consistency_ratio if options else None
    )
    candidates, summary = detector.detect(mapped_txns)

    # If combined statements overlap in dates and share the same merchant across multiple
    # distinct plans/uploads (e.g. Netflix on two cards), combining rows breaks cadence.
    # Rescue per-slip recurring streams cleanly when splitting by upload reveals recurring plans.
    if upload_id is None and candidates:
        upload_labels = _build_upload_labels(db, user_id)
        merchants_to_split: set[str] = set()

        eligible_by_merchant: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in mapped_txns:
            if row.get("eligible_for_detection"):
                eligible_by_merchant[row["normalized_merchant"]].append(row)

        for cand in candidates:
            if cand["is_recurring_candidate"]:
                continue
            m_name = cand["merchant"]
            m_rows = eligible_by_merchant.get(m_name, [])
            distinct_uploads = {row_upload_ids[r["row_number"]] for r in m_rows}
            if len(distinct_uploads) <= 1:
                continue

            probe_rows = []
            for r in m_rows:
                uid = row_upload_ids[r["row_number"]]
                copy_r = dict(r)
                copy_r["normalized_merchant"] = f"{m_name} ({upload_labels.get(uid, str(uid)[:8])})"
                probe_rows.append(copy_r)

            probe_candidates, _ = detector.detect(probe_rows)
            if any(pc["is_recurring_candidate"] for pc in probe_candidates):
                merchants_to_split.add(m_name)

        if merchants_to_split:
            for row in mapped_txns:
                if row["normalized_merchant"] in merchants_to_split:
                    uid = row_upload_ids[row["row_number"]]
                    row["normalized_merchant"] = (
                        f"{row['normalized_merchant']} ({upload_labels.get(uid, str(uid)[:8])})"
                    )
            candidates, summary = detector.detect(mapped_txns)

    summary_dict = summary.to_dict()

    return {
        "detected_at": now_iso,
        "total_merchant_groups": len(candidates),
        "recurring_candidates_count": sum(1 for c in candidates if c["is_recurring_candidate"]),
        "confirmed_recurring_count": sum(1 for c in candidates if c["is_confirmed_recurring"]),
        "subscriptions": candidates,
        "summary": summary_dict,
        "mapped_transactions": mapped_txns,
    }


def resolve_user_merchant_detail(
    db: Session,
    user_id: UUID,
    merchant_query: str,
    upload_id: UUID | None = None,
) -> dict[str, Any] | None:
    """Look up detection details for a merchant belonging to user_id."""
    result = run_user_subscription_detection(db, user_id=user_id, upload_id=upload_id)
    candidates = result["subscriptions"]
    if not candidates:
        return None

    normalizer = MerchantNormalizer()
    resolved = normalizer.resolve_query(merchant_query)
    raw_upper = merchant_query.strip().upper()

    match = None
    for candidate in candidates:
        c_upper = candidate["merchant"].upper()
        if c_upper == resolved.upper() or c_upper.startswith(f"{resolved.upper()} ("):
            match = candidate
            break
    if match is None:
        for candidate in candidates:
            c_upper = candidate["merchant"].upper()
            if c_upper == raw_upper or c_upper.startswith(f"{raw_upper} ("):
                match = candidate
                break
    if match is None:
        for candidate in candidates:
            if raw_upper in candidate["merchant"].upper() or any(
                raw_upper in desc.upper() for desc in candidate["original_descriptions"]
            ):
                match = candidate
                break

    if match is None:
        return None

    excluded_related = [
        {
            "row_number": t["row_number"],
            "transaction_date": t["transaction_date"],
            "description": t["description"],
            "amount": t["amount"],
            "transaction_type": t["transaction_type"],
            "transaction_reference": t["transaction_reference"],
            "exclusion_reason": t["exclusion_reason"],
        }
        for t in result["mapped_transactions"]
        if t["normalized_merchant"].upper() == match["merchant"].upper()
        and not t["eligible_for_detection"]
    ]

    return {
        "queried_merchant": merchant_query,
        "resolved_merchant": match["merchant"],
        "subscription": match,
        "excluded_related_transactions": excluded_related,
    }
