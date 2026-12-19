from datetime import date
import hashlib
import io
from pathlib import Path
import re
from typing import Literal
import uuid
import zipfile

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.config import settings
from app.core.exceptions import AppException
from app.core.rate_limit import get_client_ip
from app.database import get_db
from app.models.user import User
from app.schemas.transaction import (
    RejectedRowDetail,
    StatementUploadResponse,
    TransactionListResponse,
    TransactionRead,
    TransactionSummaryResponse,
    UploadListItem,
)
from app.services.audit_service import log_audit
from app.services.statement_parser import StatementParseError
from app.services.transaction_service import (
    delete_user_transaction,
    delete_user_upload,
    find_existing_upload_by_sha256,
    get_transaction_for_user,
    get_upload_date_bounds,
    get_user_transaction_summary,
    import_statement_upload,
    list_user_transactions_paginated,
    list_user_uploads,
)

router = APIRouter(prefix="/transactions", tags=["transactions"])

_ALLOWED_EXTENSIONS = {".csv", ".xlsx"}
_READ_CHUNK_BYTES = 64 * 1024
_REJECTED_DETAILS_CAP = 50


def _sanitize_original_filename(filename: str | None) -> str:
    base = Path(filename or "statement").name
    cleaned = re.sub(r"[\x00-\x1f\x7f]+", "_", base).strip()
    return (cleaned or "statement")[:255]


async def _read_upload_with_limit(upload_file: UploadFile, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload_file.read(_READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise AppException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"Uploaded file exceeds maximum size of {settings.max_upload_mb} MB.",
                code="FILE_TOO_LARGE",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _validate_file_content(file_bytes: bytes, ext: str) -> None:
    if not file_bytes:
        raise AppException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Uploaded file is empty.",
            code="EMPTY_FILE",
        )
    if ext == ".xlsx":
        if not zipfile.is_zipfile(io.BytesIO(file_bytes)):
            raise AppException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="File content is not a valid XLSX archive.",
                code="INVALID_XLSX",
            )
    elif ext == ".csv":
        if b"\x00" in file_bytes:
            raise AppException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="CSV file contains invalid binary bytes.",
                code="INVALID_CSV",
            )
        try:
            file_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                file_bytes.decode("latin-1")
            except UnicodeDecodeError as exc:
                raise AppException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="CSV file cannot be decoded as text.",
                    code="INVALID_CSV",
                ) from exc


@router.post(
    "/upload",
    response_model=StatementUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_statement(
    request: Request,
    response: Response,
    file: UploadFile = File(...),
    consent: bool | None = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StatementUploadResponse:
    """Upload, parse, deduplicate, and import a CSV or XLSX bank statement."""
    client_ip = get_client_ip(request)
    if consent is not True:
        raise AppException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit consent (consent=true) is required before processing a statement.",
            code="CONSENT_REQUIRED",
        )

    ext = Path(file.filename or "").suffix.lower()
    if ext not in _ALLOWED_EXTENSIONS:
        raise AppException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Unsupported file type. Only .csv and .xlsx statements are accepted.",
            code="UNSUPPORTED_FILE_TYPE",
        )

    file_bytes = await _read_upload_with_limit(file, settings.max_upload_bytes)
    _validate_file_content(file_bytes, ext)

    sanitized_name = _sanitize_original_filename(file.filename)
    file_sha256 = hashlib.sha256(file_bytes).hexdigest()

    # Record user consent before processing statement contents
    log_audit(
        db,
        action="STATEMENT_CONSENT",
        user_id=current_user.id,
        entity_type="transaction_upload",
        ip=client_ip,
        details={"consent": True},
    )
    db.commit()

    upload_root = settings.resolved_upload_dir
    user_dir = upload_root / str(current_user.id)
    user_dir.mkdir(parents=True, exist_ok=True)
    generated_name = f"{uuid.uuid4()}{ext}"
    stored_path = user_dir / generated_name
    storage_key = f"{current_user.id}/{generated_name}"
    stored_path.write_bytes(file_bytes)

    existing = find_existing_upload_by_sha256(db, current_user.id, file_sha256)
    if existing is not None:
        stored_path.unlink(missing_ok=True)
        date_from, date_to = get_upload_date_bounds(db, current_user.id, existing.id)
        response.status_code = status.HTTP_200_OK
        return StatementUploadResponse(
            upload_id=existing.id,
            status=existing.status,
            original_filename=existing.original_filename,
            duplicate_file=True,
            total_rows=existing.total_rows,
            imported_rows=existing.imported_rows,
            duplicate_rows=existing.duplicate_rows,
            rejected_rows=existing.rejected_rows,
            rejected_details=[],
            date_from=date_from,
            date_to=date_to,
        )

    try:
        upload, parsed, date_from, date_to = import_statement_upload(
            db,
            user_id=current_user.id,
            original_filename=sanitized_name,
            storage_key=storage_key,
            file_type=ext.lstrip("."),
            file_sha256=file_sha256,
            file_bytes=file_bytes,
            ext=ext,
            max_rows=settings.max_upload_rows,
            ip=client_ip,
        )
    except StatementParseError as exc:
        raise AppException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=exc.detail,
            code=exc.code,
        ) from exc

    rejected_details = [
        RejectedRowDetail(
            row=item["row_number"],
            code=item["reason_code"],
            reason=item["reason"],
        )
        for item in parsed.rejected_rows[:_REJECTED_DETAILS_CAP]
    ]

    return StatementUploadResponse(
        upload_id=upload.id,
        status=upload.status,
        original_filename=upload.original_filename,
        duplicate_file=False,
        total_rows=upload.total_rows,
        imported_rows=upload.imported_rows,
        duplicate_rows=upload.duplicate_rows,
        rejected_rows=upload.rejected_rows,
        rejected_details=rejected_details,
        date_from=date_from,
        date_to=date_to,
    )


@router.get("", response_model=TransactionListResponse)
def list_transactions(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    transaction_type: str | None = Query(default=None, pattern="^(?i)(DEBIT|CREDIT)$"),
    merchant: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=200),
    upload_id: uuid.UUID | None = Query(default=None),
    sort_by: Literal["date", "amount"] = Query(default="date"),
    sort_order: Literal["asc", "desc"] = Query(default="desc"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TransactionListResponse:
    """List the authenticated user's transactions with filtering and pagination."""
    items, total = list_user_transactions_paginated(
        db,
        current_user.id,
        limit=limit,
        offset=offset,
        start_date=start_date,
        end_date=end_date,
        transaction_type=transaction_type,
        merchant=merchant,
        q=q,
        upload_id=upload_id,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    return TransactionListResponse(
        items=[TransactionRead.model_validate(tx) for tx in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/summary", response_model=TransactionSummaryResponse)
def transaction_summary(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    upload_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TransactionSummaryResponse:
    """Return exact Decimal financial aggregates, monthly series, and top 5 debit merchants."""
    summary = get_user_transaction_summary(
        db,
        current_user.id,
        start_date=start_date,
        end_date=end_date,
        upload_id=upload_id,
    )
    return TransactionSummaryResponse(**summary)


@router.get("/uploads", response_model=list[UploadListItem])
def list_uploads(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[UploadListItem]:
    """List statement uploads belonging to the authenticated user, newest first."""
    uploads = list_user_uploads(db, current_user.id)
    return [UploadListItem.model_validate(u) for u in uploads]


@router.delete("/uploads/{upload_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_upload(
    upload_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Delete an upload, cascade-delete its transactions, and remove the stored file."""
    deleted = delete_user_upload(
        db,
        current_user.id,
        upload_id,
        upload_root=settings.resolved_upload_dir,
        ip=get_client_ip(request),
    )
    if not deleted:
        raise AppException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Upload not found.",
            code="UPLOAD_NOT_FOUND",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{transaction_id}", response_model=TransactionRead)
def get_transaction(
    transaction_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TransactionRead:
    """Return a single transaction belonging to the authenticated user."""
    tx = get_transaction_for_user(db, current_user.id, transaction_id)
    if tx is None:
        raise AppException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Transaction not found.",
            code="TRANSACTION_NOT_FOUND",
        )
    return TransactionRead.model_validate(tx)


@router.delete("/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transaction(
    transaction_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Hard-delete a single transaction owned by the authenticated user."""
    deleted = delete_user_transaction(
        db,
        current_user.id,
        transaction_id,
        ip=get_client_ip(request),
    )
    if not deleted:
        raise AppException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Transaction not found.",
            code="TRANSACTION_NOT_FOUND",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
