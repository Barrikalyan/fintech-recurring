from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models.transaction import Transaction, TransactionUpload
from app.services.audit_service import log_audit
from app.services.statement_parser import ParsedStatementResult, StatementParseError, parse_statement_bytes
from app.utils.fingerprint import assign_occurrence_indexes, generate_transaction_fingerprint
from app.utils.merchant import normalize_merchant


def get_user_transactions(
    db: Session,
    user_id: UUID,
    start_date: date | None = None,
    end_date: date | None = None,
    transaction_type: str | None = None,
    merchant_name: str | None = None,
) -> list[Transaction]:
    """Return transactions belonging to user_id, ordered chronologically by transaction_date."""
    stmt = select(Transaction).where(Transaction.user_id == user_id)

    if start_date is not None:
        stmt = stmt.where(Transaction.transaction_date >= start_date)
    if end_date is not None:
        stmt = stmt.where(Transaction.transaction_date <= end_date)
    if transaction_type is not None:
        stmt = stmt.where(Transaction.transaction_type == transaction_type)
    if merchant_name is not None:
        stmt = stmt.where(Transaction.merchant_name == merchant_name)

    stmt = stmt.order_by(
        Transaction.transaction_date.asc(),
        Transaction.created_at.asc(),
        Transaction.id.asc(),
    )
    return list(db.scalars(stmt).all())


def get_transaction_for_user(
    db: Session,
    user_id: UUID,
    transaction_id: UUID,
) -> Transaction | None:
    """Return a single transaction only if it belongs to user_id; otherwise None."""
    stmt = select(Transaction).where(
        Transaction.id == transaction_id,
        Transaction.user_id == user_id,
    )
    return db.scalar(stmt)


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_user_transactions_paginated(
    db: Session,
    user_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
    start_date: date | None = None,
    end_date: date | None = None,
    transaction_type: str | None = None,
    merchant: str | None = None,
    q: str | None = None,
    upload_id: UUID | None = None,
    sort_by: str = "date",
    sort_order: str = "desc",
) -> tuple[list[Transaction], int]:
    """Return paginated transactions for user_id with deterministic sorting, plus total count."""
    filters = [Transaction.user_id == user_id]
    if start_date is not None:
        filters.append(Transaction.transaction_date >= start_date)
    if end_date is not None:
        filters.append(Transaction.transaction_date <= end_date)
    if transaction_type is not None:
        filters.append(Transaction.transaction_type == transaction_type.strip().upper())
    if merchant is not None:
        filters.append(Transaction.merchant_name == merchant)
    if upload_id is not None:
        filters.append(Transaction.upload_id == upload_id)
    if q is not None and q.strip():
        escaped = _escape_like(q.strip())
        filters.append(Transaction.description.ilike(f"%{escaped}%", escape="\\"))

    if sort_by == "amount":
        order_clauses = (
            (Transaction.amount.asc(), Transaction.transaction_date.asc(), Transaction.id.asc())
            if sort_order == "asc"
            else (Transaction.amount.desc(), Transaction.transaction_date.desc(), Transaction.id.desc())
        )
    else:
        order_clauses = (
            (Transaction.transaction_date.asc(), Transaction.created_at.asc(), Transaction.id.asc())
            if sort_order == "asc"
            else (Transaction.transaction_date.desc(), Transaction.id.desc())
        )

    total = int(db.scalar(select(func.count(Transaction.id)).where(*filters)) or 0)
    stmt = (
        select(Transaction)
        .where(*filters)
        .order_by(*order_clauses)
        .limit(limit)
        .offset(offset)
    )
    items = list(db.scalars(stmt).all())
    return items, total


def get_user_transaction_summary(
    db: Session,
    user_id: UUID,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    upload_id: UUID | None = None,
) -> dict[str, Any]:
    """Compute exact Decimal financial aggregates for user_id using SQL aggregation."""
    filters = [Transaction.user_id == user_id]
    if start_date is not None:
        filters.append(Transaction.transaction_date >= start_date)
    if end_date is not None:
        filters.append(Transaction.transaction_date <= end_date)
    if upload_id is not None:
        filters.append(Transaction.upload_id == upload_id)

    debit_expr = func.coalesce(
        func.sum(case((Transaction.transaction_type == "DEBIT", Transaction.amount), else_=Decimal("0.00"))),
        Decimal("0.00"),
    )
    credit_expr = func.coalesce(
        func.sum(case((Transaction.transaction_type == "CREDIT", Transaction.amount), else_=Decimal("0.00"))),
        Decimal("0.00"),
    )

    agg_row = db.execute(
        select(
            func.count(Transaction.id),
            debit_expr,
            credit_expr,
            func.min(Transaction.transaction_date),
            func.max(Transaction.transaction_date),
        ).where(*filters)
    ).one()

    total_transactions = int(agg_row[0] or 0)
    total_debit = Decimal(agg_row[1] or 0).quantize(Decimal("0.01"))
    total_credit = Decimal(agg_row[2] or 0).quantize(Decimal("0.01"))
    net = (total_credit - total_debit).quantize(Decimal("0.01"))

    month_col = func.to_char(Transaction.transaction_date, "YYYY-MM")
    month_rows = db.execute(
        select(
            month_col.label("month"),
            debit_expr.label("debit"),
            credit_expr.label("credit"),
            func.count(Transaction.id).label("count"),
        )
        .where(*filters)
        .group_by(month_col)
        .order_by(month_col.asc())
    ).all()

    by_month = [
        {
            "month": row.month,
            "debit": Decimal(row.debit or 0).quantize(Decimal("0.01")),
            "credit": Decimal(row.credit or 0).quantize(Decimal("0.01")),
            "count": int(row.count or 0),
        }
        for row in month_rows
    ]

    merchant_label = func.coalesce(Transaction.merchant_name, "Unclassified")
    merchant_debit_sum = func.coalesce(func.sum(Transaction.amount), Decimal("0.00"))
    top_merchant_rows = db.execute(
        select(
            merchant_label.label("merchant"),
            merchant_debit_sum.label("total_debit"),
            func.count(Transaction.id).label("count"),
        )
        .where(*filters, Transaction.transaction_type == "DEBIT")
        .group_by(merchant_label)
        .order_by(merchant_debit_sum.desc(), merchant_label.asc())
        .limit(5)
    ).all()

    top_merchants = [
        {
            "merchant": row.merchant,
            "total_debit": Decimal(row.total_debit or 0).quantize(Decimal("0.01")),
            "count": int(row.count or 0),
        }
        for row in top_merchant_rows
    ]

    return {
        "total_transactions": total_transactions,
        "total_debit": total_debit,
        "total_credit": total_credit,
        "net": net,
        "date_from": agg_row[3],
        "date_to": agg_row[4],
        "by_month": by_month,
        "top_merchants": top_merchants,
    }


def delete_user_transaction(
    db: Session,
    user_id: UUID,
    transaction_id: UUID,
    *,
    ip: str | None = None,
) -> bool:
    """Hard-delete a transaction owned by user_id and write a TRANSACTION_DELETE audit log."""
    tx = get_transaction_for_user(db, user_id, transaction_id)
    if tx is None:
        return False

    db.delete(tx)
    log_audit(
        db,
        action="TRANSACTION_DELETE",
        user_id=user_id,
        entity_type="transaction",
        entity_id=str(transaction_id),
        ip=ip,
    )
    db.commit()
    return True


def list_user_uploads(db: Session, user_id: UUID) -> list[TransactionUpload]:
    """Return all uploads belonging to user_id ordered newest first."""
    stmt = (
        select(TransactionUpload)
        .where(TransactionUpload.user_id == user_id)
        .order_by(TransactionUpload.uploaded_at.desc(), TransactionUpload.id.desc())
    )
    return list(db.scalars(stmt).all())


def get_upload_date_bounds(db: Session, user_id: UUID, upload_id: UUID) -> tuple[date | None, date | None]:
    row = db.execute(
        select(func.min(Transaction.transaction_date), func.max(Transaction.transaction_date)).where(
            Transaction.user_id == user_id,
            Transaction.upload_id == upload_id,
        )
    ).one()
    return row[0], row[1]


def delete_user_upload(
    db: Session,
    user_id: UUID,
    upload_id: UUID,
    *,
    upload_root: Path,
    ip: str | None = None,
) -> bool:
    """Delete an upload, cascade its transactions, remove stored file, and write audit log."""
    upload = db.scalar(
        select(TransactionUpload).where(
            TransactionUpload.id == upload_id,
            TransactionUpload.user_id == user_id,
        )
    )
    if upload is None:
        return False

    storage_key = upload.storage_key
    db.delete(upload)
    log_audit(
        db,
        action="UPLOAD_DELETE",
        user_id=user_id,
        entity_type="transaction_upload",
        entity_id=str(upload_id),
        ip=ip,
    )
    db.commit()

    if storage_key:
        root_resolved = upload_root.resolve()
        candidate = (root_resolved / storage_key).resolve()
        if str(candidate).startswith(str(root_resolved)) and candidate.is_file():
            candidate.unlink(missing_ok=True)

    return True


def find_existing_upload_by_sha256(
    db: Session,
    user_id: UUID,
    file_sha256: str,
) -> TransactionUpload | None:
    return db.scalar(
        select(TransactionUpload).where(
            TransactionUpload.user_id == user_id,
            TransactionUpload.file_sha256 == file_sha256,
        )
    )


def import_statement_upload(
    db: Session,
    *,
    user_id: UUID,
    original_filename: str,
    storage_key: str,
    file_type: str,
    file_sha256: str,
    file_bytes: bytes,
    ext: str,
    max_rows: int,
    ip: str | None = None,
) -> tuple[TransactionUpload, ParsedStatementResult, date | None, date | None]:
    """Execute the synchronous statement import pipeline inside a single DB transaction."""
    upload = TransactionUpload(
        user_id=user_id,
        original_filename=original_filename,
        storage_key=storage_key,
        file_type=file_type,
        file_sha256=file_sha256,
        status="PROCESSING",
        total_rows=0,
        imported_rows=0,
        duplicate_rows=0,
        rejected_rows=0,
    )
    db.add(upload)
    db.flush()

    try:
        parsed = parse_statement_bytes(file_bytes, ext, max_rows=max_rows)
    except StatementParseError as exc:
        upload.status = "FAILED"
        upload.error_message = exc.detail
        db.commit()
        raise

    raw_row_dicts = [
        {
            "transaction_date": row.transaction_date,
            "description": row.description,
            "amount": row.amount,
            "transaction_type": row.transaction_type,
            "reference_id": row.reference_id,
            "merchant_name": normalize_merchant(row.description),
        }
        for row in parsed.valid_rows
    ]

    indexed_rows = assign_occurrence_indexes(raw_row_dicts)
    insert_records: list[dict[str, Any]] = []
    for row in indexed_rows:
        fp = generate_transaction_fingerprint(
            user_id=user_id,
            transaction_date=row["transaction_date"],
            description=row["description"],
            amount=row["amount"],
            transaction_type=row["transaction_type"],
            reference_id=row.get("reference_id"),
            occurrence_index=row["occurrence_index"],
        )
        insert_records.append(
            {
                "user_id": user_id,
                "upload_id": upload.id,
                "transaction_date": row["transaction_date"],
                "description": row["description"],
                "merchant_name": row["merchant_name"],
                "amount": row["amount"],
                "transaction_type": row["transaction_type"],
                "reference_id": row.get("reference_id"),
                "fingerprint": fp,
            }
        )

    imported_count = 0
    if insert_records:
        stmt = (
            pg_insert(Transaction)
            .values(insert_records)
            .on_conflict_do_nothing(index_elements=["user_id", "fingerprint"])
            .returning(Transaction.id)
        )
        inserted_ids = list(db.scalars(stmt).all())
        imported_count = len(inserted_ids)

    valid_count = len(insert_records)
    duplicate_count = valid_count - imported_count
    rejected_count = len(parsed.rejected_rows)

    upload.total_rows = parsed.total_rows
    upload.imported_rows = imported_count
    upload.duplicate_rows = duplicate_count
    upload.rejected_rows = rejected_count
    upload.status = "COMPLETED"

    log_audit(
        db,
        action="STATEMENT_UPLOAD",
        user_id=user_id,
        entity_type="transaction_upload",
        entity_id=str(upload.id),
        ip=ip,
        details={
            "total_rows": parsed.total_rows,
            "imported_rows": imported_count,
            "duplicate_rows": duplicate_count,
            "rejected_rows": rejected_count,
        },
    )
    db.commit()
    db.refresh(upload)

    dates = [r.transaction_date for r in parsed.valid_rows]
    date_from = min(dates) if dates else None
    date_to = max(dates) if dates else None
    return upload, parsed, date_from, date_to
