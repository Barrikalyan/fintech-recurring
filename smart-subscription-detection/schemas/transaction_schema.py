"""Pydantic schemas for transaction upload and retrieval endpoints."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class TransactionRecordSchema(BaseModel):
    row_number: int
    transaction_date: str
    description: str
    amount: float
    transaction_type: str
    transaction_reference: Optional[str] = None
    currency: str = "INR"
    cleaned_description: str
    normalized_merchant: str
    merchant_category: str
    merchant_confidence: float
    merchant_match_method: str
    is_known_merchant: bool
    is_duplicate: bool
    is_refund: bool
    eligible_for_detection: bool
    exclusion_reason: Optional[str] = None
    original_data: Dict[str, Any] = Field(default_factory=dict)


class InvalidTransactionSchema(BaseModel):
    row_number: int
    raw_data: Dict[str, Any]
    errors: List[str]


class TransactionUploadResponse(BaseModel):
    message: str
    filename: str
    consent_confirmed: bool
    total_rows: int
    processed_count: int
    invalid_count: int
    duplicate_count: int
    credit_count: int
    refund_count: int
    total_debit_rows: int
    eligible_debit_count: int
    columns_mapped: Dict[str, str]
    warnings: List[str] = Field(default_factory=list)
    invalid_records: List[InvalidTransactionSchema] = Field(default_factory=list)
    uploaded_at: str


class TransactionListResponse(BaseModel):
    upload_metadata: Optional[Dict[str, Any]] = None
    total_stored: int
    returned_count: int
    duplicate_count: int
    credit_count: int
    refund_count: int
    eligible_debit_count: int
    transactions: List[TransactionRecordSchema]
    invalid_records: List[InvalidTransactionSchema] = Field(default_factory=list)
