"""FastAPI routes for uploading, validating, and inspecting transaction records."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status

from config.settings import settings
from schemas.transaction_schema import (
    InvalidTransactionSchema,
    TransactionListResponse,
    TransactionRecordSchema,
    TransactionUploadResponse,
)
from services.merchant_normalizer import MerchantNormalizer
from services.transaction_processor import (
    TransactionProcessor,
    TransactionValidationError,
)
from storage.repository import TransactionRepository, get_repository

logger = logging.getLogger("smart_subscription_detection.transactions")

router = APIRouter(prefix="/transactions", tags=["Transactions"])


def _validate_upload_metadata(file: UploadFile) -> str:
    filename = file.filename or ""
    ext = Path(filename).suffix.lower()
    if ext not in settings.allowed_extensions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only CSV (.csv) files are accepted.",
        )

    content_type = (file.content_type or "").split(";")[0].strip().lower()
    if content_type and content_type not in settings.allowed_content_types:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported content type '{content_type}'. Upload a valid CSV file.",
        )
    return Path(filename).name


@router.post(
    "/upload",
    response_model=TransactionUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and process bank transactions CSV",
    description=(
        "Validates, cleans, normalizes merchants, separates debits from credits/refunds, "
        "identifies exact duplicates, and stores processed transaction records locally. "
        "Requires explicit user consent (consent=true)."
    ),
)
async def upload_transactions(
    file: UploadFile = File(..., description="Bank transaction history in CSV format."),
    consent: bool = Form(
        False,
        description="Explicit user consent to analyze this transaction file locally.",
    ),
    repo: TransactionRepository = Depends(get_repository),
) -> TransactionUploadResponse:
    if settings.require_explicit_consent and not consent:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Explicit user consent is required before processing financial transaction data. "
                "Set consent=true to proceed."
            ),
        )

    safe_filename = _validate_upload_metadata(file)

    try:
        # Read at most max_size + 1 bytes to prevent unbounded memory consumption
        content = await file.read(settings.max_upload_size_bytes + 1)
    finally:
        await file.close()

    if len(content) > settings.max_upload_size_bytes:
        limit_mb = settings.max_upload_size_bytes / (1024 * 1024)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {limit_mb:.1f} MB.",
        )

    processor = TransactionProcessor(merchant_normalizer=MerchantNormalizer())
    try:
        result = processor.process_csv_bytes(content, filename=safe_filename)
    except TransactionValidationError as exc:
        logger.warning("CSV upload rejected during validation (reason=%s)", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    metadata = repo.save_upload(result)

    # Privacy-safe logging: log aggregate counts ONLY, never raw narrations or amounts
    logger.info(
        "Processed upload: total=%d valid=%d invalid=%d duplicates=%d credits=%d refunds=%d eligible_debits=%d",
        result.total_rows,
        result.valid_count,
        result.invalid_count,
        result.duplicate_count,
        result.credit_count,
        result.refund_count,
        result.debit_count,
    )

    return TransactionUploadResponse(
        message="Transaction CSV processed successfully.",
        filename=safe_filename,
        consent_confirmed=consent,
        total_rows=result.total_rows,
        processed_count=result.valid_count,
        invalid_count=result.invalid_count,
        duplicate_count=result.duplicate_count,
        credit_count=result.credit_count,
        refund_count=result.refund_count,
        total_debit_rows=result.total_debit_rows,
        eligible_debit_count=result.debit_count,
        columns_mapped=result.columns_mapped,
        warnings=result.warnings,
        invalid_records=[InvalidTransactionSchema(**r.to_dict()) for r in result.invalid_records],
        uploaded_at=metadata["uploaded_at"],
    )


@router.get(
    "",
    response_model=TransactionListResponse,
    summary="Retrieve processed transaction records",
    description="Returns stored transactions with optional filtering by type, merchant, duplicates, and refunds.",
)
def list_transactions(
    transaction_type: Optional[str] = Query(
        default=None,
        pattern="^(debit|credit)$",
        description="Filter by transaction type ('debit' or 'credit').",
    ),
    merchant: Optional[str] = Query(
        default=None,
        description="Filter by merchant name (supports original or normalized names).",
    ),
    include_duplicates: bool = Query(default=True),
    include_refunds: bool = Query(default=True),
    include_invalid: bool = Query(default=True),
    limit: int = Query(default=200, ge=1, le=2000),
    offset: int = Query(default=0, ge=0),
    repo: TransactionRepository = Depends(get_repository),
) -> TransactionListResponse:
    all_txns = repo.get_transactions()
    metadata = repo.get_upload_metadata()
    invalid_records = repo.get_invalid_records() if include_invalid else []

    filtered = all_txns
    if transaction_type is not None:
        filtered = [t for t in filtered if t["transaction_type"] == transaction_type]
    if not include_duplicates:
        filtered = [t for t in filtered if not t["is_duplicate"]]
    if not include_refunds:
        filtered = [t for t in filtered if not t["is_refund"]]
    if merchant is not None and merchant.strip():
        needle = merchant.strip().upper()
        normalizer = MerchantNormalizer()
        resolved = normalizer.resolve_query(merchant)
        filtered = [
            t
            for t in filtered
            if t["normalized_merchant"] == resolved
            or needle in t["normalized_merchant"].upper()
            or needle in t["description"].upper()
        ]

    page = filtered[offset : offset + limit]

    return TransactionListResponse(
        upload_metadata=metadata,
        total_stored=len(all_txns),
        returned_count=len(page),
        duplicate_count=sum(1 for t in all_txns if t["is_duplicate"]),
        credit_count=sum(1 for t in all_txns if t["transaction_type"] == "credit"),
        refund_count=sum(1 for t in all_txns if t["is_refund"]),
        eligible_debit_count=sum(1 for t in all_txns if t["eligible_for_detection"]),
        transactions=[TransactionRecordSchema(**t) for t in page],
        invalid_records=[InvalidTransactionSchema(**r) for r in invalid_records],
    )
