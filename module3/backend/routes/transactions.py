"""
Routes for CSV upload, transaction history retrieval, sample CSV download, and data clearing.
"""

from pathlib import Path
from typing import Optional
import uuid
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from database.db import get_db
from database.models import AlertRecord, AnalysisRun, InvestigationRecord, TransactionRecord
from schemas import TransactionOut, UploadResponse
from services.transaction_cleaner import parse_and_clean_csv

router = APIRouter(prefix="/api/transactions", tags=["Transactions"])

SAMPLE_CSV_PATH = Path(__file__).resolve().parent.parent.parent / "sample_data" / "transactions.csv"
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


def _delete_dataset(db: Session) -> dict[str, int]:
    deleted_alerts = db.query(AlertRecord).delete()
    deleted_runs = db.query(AnalysisRun).delete()
    deleted_investigations = db.query(InvestigationRecord).delete()
    deleted_transactions = db.query(TransactionRecord).delete()
    return {
        "deleted_transactions": deleted_transactions,
        "deleted_alerts": deleted_alerts,
        "deleted_runs": deleted_runs,
        "deleted_investigations": deleted_investigations,
    }


@router.post("/upload", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_transactions_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """
    Upload a CSV file containing recurring payment transactions.
    Validates schema, cleans merchant names, parses amounts & dates,
    replaces the stored dataset with valid rows, and stores them in SQLite.
    """
    if not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No file provided.",
        )

    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only CSV (.csv) files are supported.",
        )

    file_bytes = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(file_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="CSV file exceeds the 10 MB upload limit.",
        )
    try:
        parsed = parse_and_clean_csv(file_bytes)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    batch_id = f"BATCH-{uuid.uuid4().hex[:8].upper()}"

    if parsed["valid_rows"]:
        _delete_dataset(db)

    for row in parsed["valid_rows"]:
        db.add(
            TransactionRecord(
                transaction_id=row["transaction_id"],
                merchant=row["merchant"],
                raw_merchant=row["raw_merchant"],
                amount=row["amount"],
                currency=row["currency"],
                date=row["date"],
                category=row["category"],
                payment_method=row["payment_method"],
                description=row["description"],
                status="Pending Analysis",
                import_batch_id=batch_id,
            )
        )

    db.commit()

    return {
        "batch_id": batch_id,
        "filename": file.filename,
        "total_rows": parsed["total_rows"],
        "imported_count": parsed["imported_count"],
        "rejected_count": parsed["rejected_count"],
        "skipped_existing_count": parsed["skipped_existing_count"],
        "errors": parsed["errors"],
        "message": (
            f"Imported {parsed['imported_count']} of {parsed['total_rows']} transaction(s); "
            f"skipped {parsed['skipped_existing_count']} existing and "
            f"rejected {parsed['rejected_count']}."
        ),
    }


@router.get("", response_model=list[TransactionOut])
def list_transactions(
    merchant: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    search: Optional[str] = Query(default=None),
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    sort_by: str = Query(default="date", pattern="^(date|amount|merchant|status|transaction_id)$"),
    sort_order: str = Query(default="desc", pattern="^(asc|desc)$"),
    db: Session = Depends(get_db),
):
    """Retrieve stored transactions with filtering and sorting."""
    query = db.query(TransactionRecord)
    if merchant and merchant != "All":
        query = query.filter(TransactionRecord.merchant == merchant)
    if status_filter and status_filter != "All":
        query = query.filter(TransactionRecord.status == status_filter)
    if search:
        pat = f"%{search.strip()}%"
        query = query.filter(
            (TransactionRecord.merchant.ilike(pat))
            | (TransactionRecord.transaction_id.ilike(pat))
            | (TransactionRecord.description.ilike(pat))
        )
    if start_date:
        query = query.filter(TransactionRecord.date >= start_date)
    if end_date:
        query = query.filter(TransactionRecord.date <= end_date)

    sort_col_map = {
        "date": TransactionRecord.date,
        "amount": TransactionRecord.amount,
        "merchant": TransactionRecord.merchant,
        "status": TransactionRecord.status,
        "transaction_id": TransactionRecord.transaction_id,
    }
    col = sort_col_map[sort_by]
    order_expr = col.asc() if sort_order == "asc" else col.desc()
    return query.order_by(order_expr, TransactionRecord.id.desc()).all()


@router.delete("")
def clear_all_data(db: Session = Depends(get_db)):
    """Clear all stored transactions, alerts, and analysis history (demo reset)."""
    deleted = _delete_dataset(db)
    db.commit()
    return {
        "message": "Cleared all transactions, alerts, analysis history, and investigations.",
        **deleted,
    }


@router.get("/sample-csv")
def download_sample_csv():
    """Download the realistic sample CSV dataset."""
    if not SAMPLE_CSV_PATH.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Sample CSV file not found on server.",
        )
    return FileResponse(
        path=SAMPLE_CSV_PATH,
        filename="sample_recurring_transactions.csv",
        media_type="text/csv",
    )
