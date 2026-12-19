from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_serializer


def _serialize_decimal_str(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.01'))}"


class TransactionRead(BaseModel):
    """Read-only transaction contract shared across backend modules."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    upload_id: UUID
    transaction_date: date
    description: str
    merchant_name: str | None = None
    amount: Decimal
    transaction_type: str

    @field_serializer("amount")
    def serialize_amount(self, value: Decimal) -> str:
        """Serialize Decimal amounts as fixed two-decimal strings (no floats)."""
        return _serialize_decimal_str(value)


class TransactionListResponse(BaseModel):
    items: list[TransactionRead]
    total: int
    limit: int
    offset: int


class RejectedRowDetail(BaseModel):
    row: int
    code: str
    reason: str


class StatementUploadResponse(BaseModel):
    upload_id: UUID
    status: str
    original_filename: str | None = None
    duplicate_file: bool
    total_rows: int
    imported_rows: int
    duplicate_rows: int
    rejected_rows: int
    rejected_details: list[RejectedRowDetail]
    date_from: date | None = None
    date_to: date | None = None


class UploadListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    original_filename: str | None = None
    file_type: str | None = None
    status: str
    total_rows: int
    imported_rows: int
    duplicate_rows: int
    rejected_rows: int
    error_message: str | None = None
    uploaded_at: datetime


class MonthlySummaryItem(BaseModel):
    month: str
    debit: Decimal
    credit: Decimal
    count: int

    @field_serializer("debit", "credit")
    def serialize_amounts(self, value: Decimal) -> str:
        return _serialize_decimal_str(value)


class TopMerchantItem(BaseModel):
    merchant: str
    total_debit: Decimal
    count: int

    @field_serializer("total_debit")
    def serialize_total_debit(self, value: Decimal) -> str:
        return _serialize_decimal_str(value)


class TransactionSummaryResponse(BaseModel):
    total_transactions: int
    total_debit: Decimal
    total_credit: Decimal
    net: Decimal
    date_from: date | None = None
    date_to: date | None = None
    by_month: list[MonthlySummaryItem]
    top_merchants: list[TopMerchantItem]

    @field_serializer("total_debit", "total_credit", "net")
    def serialize_totals(self, value: Decimal) -> str:
        return _serialize_decimal_str(value)
