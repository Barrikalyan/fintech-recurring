"""FastAPI routes for subscription detection, merchant details, and expense summaries."""

from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status

from schemas.subscription_schema import (
    DetectionRequestOptions,
    DetectionResponse,
    ExpenseSummaryResponse,
    MerchantDetailResponse,
    SubscriptionCandidateSchema,
    SubscriptionListResponse,
)
from services.merchant_normalizer import MerchantNormalizer
from services.subscription_detector import SubscriptionDetector
from storage.repository import TransactionRepository, get_repository

logger = logging.getLogger("smart_subscription_detection.subscriptions")

router = APIRouter(prefix="/subscriptions", tags=["Subscriptions"])


def _run_detection_and_store(
    repo: TransactionRepository,
    options: Optional[DetectionRequestOptions] = None,
) -> tuple[list[dict], dict, dict]:
    """Execute detection over stored transactions and persist results."""
    transactions = repo.get_transactions()
    if not transactions:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No processed transactions found. Upload a CSV via POST /transactions/upload first.",
        )

    # Allow optional threshold overrides without mutating global config
    if options and (
        options.similarity_threshold is not None or options.alias_threshold is not None
    ):
        normalizer = MerchantNormalizer(
            alias_threshold=options.alias_threshold,
            similarity_threshold=options.similarity_threshold,
        )
        raw_descriptions = [t["description"] for t in transactions]
        renormalized = normalizer.normalize_batch(raw_descriptions)
        working_txns = []
        for t, norm in zip(transactions, renormalized):
            updated = dict(t)
            updated["cleaned_description"] = norm.cleaned_description
            updated["normalized_merchant"] = norm.normalized_name
            updated["merchant_category"] = norm.category
            updated["merchant_confidence"] = norm.confidence_score
            updated["merchant_match_method"] = norm.match_method
            updated["is_known_merchant"] = norm.is_known_merchant
            working_txns.append(updated)
    else:
        working_txns = transactions

    detector = SubscriptionDetector(
        min_consistency_ratio=(
            options.min_interval_consistency_ratio if options else None
        )
    )
    candidates, summary = detector.detect(working_txns)
    summary_dict = summary.to_dict()
    metadata = repo.save_detection_results(candidates, summary_dict)

    logger.info(
        "Detection completed: groups=%d recurring=%d confirmed=%d",
        metadata["total_merchant_groups"],
        metadata["recurring_candidates_count"],
        metadata["confirmed_recurring_count"],
    )
    return candidates, summary_dict, metadata


@router.post(
    "/detect",
    response_model=DetectionResponse,
    summary="Run recurring payment and subscription detection",
    description=(
        "Analyzes stored clean debit transactions to group merchants, detect billing cadences, "
        "identify price increases/decreases/variability, compute heuristic confidence scores, "
        "and calculate recurring expense estimates."
    ),
)
def detect_subscriptions(
    options: Optional[DetectionRequestOptions] = Body(default=None),
    repo: TransactionRepository = Depends(get_repository),
) -> DetectionResponse:
    candidates, summary_dict, metadata = _run_detection_and_store(repo, options=options)
    return DetectionResponse(
        message="Subscription detection completed successfully.",
        detected_at=metadata["detected_at"],
        total_merchant_groups=metadata["total_merchant_groups"],
        recurring_candidates_count=metadata["recurring_candidates_count"],
        confirmed_recurring_count=metadata["confirmed_recurring_count"],
        subscriptions=[SubscriptionCandidateSchema(**c) for c in candidates],
        summary=ExpenseSummaryResponse(**summary_dict),
    )


@router.get(
    "",
    response_model=SubscriptionListResponse,
    summary="Retrieve detected recurring payment candidates",
    description="Returns detected subscription candidates with optional filtering.",
)
def list_subscriptions(
    classification: Optional[str] = Query(
        default=None,
        description="Filter by classification: strong_recurring_candidate, possible_recurring, not_confirmed, insufficient_evidence.",
    ),
    frequency: Optional[str] = Query(
        default=None,
        description="Filter by frequency: weekly, biweekly, monthly, quarterly, half_yearly, yearly, irregular, one_time.",
    ),
    price_status: Optional[str] = Query(
        default=None,
        description="Filter by price_status: stable, price_increased, price_decreased, variable, single_payment.",
    ),
    include_non_recurring: bool = Query(
        default=True,
        description="Set false to return only recurring candidates (strong + possible).",
    ),
    min_confidence: Optional[float] = Query(default=None, ge=0.0, le=100.0),
    repo: TransactionRepository = Depends(get_repository),
) -> SubscriptionListResponse:
    candidates = repo.get_detection_results()
    metadata = repo.get_detection_metadata()

    if candidates is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Subscription detection has not been run yet. Call POST /subscriptions/detect first.",
        )

    filtered = candidates
    if not include_non_recurring:
        filtered = [c for c in filtered if c["is_recurring_candidate"]]
    if classification:
        filtered = [c for c in filtered if c["classification"] == classification]
    if frequency:
        filtered = [c for c in filtered if c["frequency"] == frequency]
    if price_status:
        filtered = [c for c in filtered if c["amount_analysis"]["price_status"] == price_status]
    if min_confidence is not None:
        filtered = [c for c in filtered if c["confidence"]["confidence_score"] >= min_confidence]

    return SubscriptionListResponse(
        detected_at=metadata["detected_at"] if metadata else None,
        total_candidates=len(candidates),
        returned_count=len(filtered),
        subscriptions=[SubscriptionCandidateSchema(**c) for c in filtered],
    )


# NOTE: Must be declared BEFORE /{merchant} so 'summary' is not captured as a merchant name.
@router.get(
    "/summary",
    response_model=ExpenseSummaryResponse,
    summary="Retrieve recurring expense summary statistics",
    description=(
        "Returns estimated monthly and annual recurring expenses (clearly separated from "
        "actual historical spend), merchant-wise expenditure, monthly breakdown, potential "
        "price changes, and documented calculation assumptions."
    ),
)
def get_subscription_summary(
    repo: TransactionRepository = Depends(get_repository),
) -> ExpenseSummaryResponse:
    summary = repo.get_detection_summary()
    if summary is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No detection summary available. Run POST /subscriptions/detect first.",
        )
    return ExpenseSummaryResponse(**summary)


@router.get(
    "/{merchant}",
    response_model=MerchantDetailResponse,
    summary="Retrieve detailed analysis for a specific merchant",
    description=(
        "Looks up a merchant using case-insensitive matching and merchant alias normalization "
        "(for example, 'netflix', 'NETFLIX.COM', or 'spotify premium')."
    ),
)
def get_merchant_detail(
    merchant: str,
    repo: TransactionRepository = Depends(get_repository),
) -> MerchantDetailResponse:
    candidates = repo.get_detection_results()
    if candidates is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Subscription detection has not been run yet. Call POST /subscriptions/detect first.",
        )

    normalizer = MerchantNormalizer()
    resolved = normalizer.resolve_query(merchant)
    raw_upper = merchant.strip().upper()

    match = None
    for candidate in candidates:
        if candidate["merchant"].upper() == resolved.upper():
            match = candidate
            break
    if match is None:
        for candidate in candidates:
            if candidate["merchant"].upper() == raw_upper:
                match = candidate
                break
    if match is None:
        # Check partial match against normalized merchant or original descriptions
        for candidate in candidates:
            if raw_upper in candidate["merchant"].upper() or any(
                raw_upper in desc.upper() for desc in candidate["original_descriptions"]
            ):
                match = candidate
                break

    if match is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No detection analysis found for merchant '{merchant}'.",
        )

    # Also surface any excluded credits/refunds/duplicates for transparency
    all_txns = repo.get_transactions()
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
        for t in all_txns
        if t["normalized_merchant"].upper() == match["merchant"].upper()
        and not t["eligible_for_detection"]
    ]

    return MerchantDetailResponse(
        queried_merchant=merchant,
        resolved_merchant=match["merchant"],
        subscription=SubscriptionCandidateSchema(**match),
        excluded_related_transactions=excluded_related,
    )
