"""
SQLAlchemy ORM models for transactions, analysis runs, and alerts.
Note: Payment credentials, card numbers, passwords, and sensitive banking details
are strictly excluded from storage.
"""

from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, Float, Integer, String, Text

from database.db import Base


def utc_now():
    return datetime.now(timezone.utc)


class TransactionRecord(Base):
    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True, index=True)
    transaction_id = Column(String(100), unique=True, nullable=False, index=True)
    merchant = Column(String(200), nullable=False, index=True)
    raw_merchant = Column(String(200), nullable=False)
    amount = Column(Float, nullable=False)
    currency = Column(String(10), nullable=False, default="INR")
    date = Column(String(20), nullable=False, index=True)  # ISO YYYY-MM-DD
    category = Column(String(100), nullable=True)
    payment_method = Column(String(100), nullable=True)
    description = Column(Text, nullable=True)
    status = Column(String(50), nullable=False, default="Pending Analysis", index=True)
    import_batch_id = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(String(64), unique=True, nullable=False, index=True)
    total_transactions = Column(Integer, nullable=False, default=0)
    total_alerts = Column(Integer, nullable=False, default=0)
    price_increase_count = Column(Integer, nullable=False, default=0)
    duplicate_count = Column(Integer, nullable=False, default=0)
    anomaly_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=utc_now, nullable=False)


class AlertRecord(Base):
    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True, index=True)
    alert_id = Column(String(64), unique=True, nullable=False, index=True)
    run_id = Column(String(64), nullable=False, index=True)
    merchant = Column(String(200), nullable=False, index=True)
    category = Column(String(64), nullable=False, index=True)
    previous_amount = Column(Float, nullable=True)
    current_amount = Column(Float, nullable=False)
    increase_amount = Column(Float, nullable=True)
    percentage_change = Column(Float, nullable=True)
    transaction_date = Column(String(20), nullable=False, index=True)
    severity = Column(String(20), nullable=False, index=True)
    reason = Column(Text, nullable=False)
    suggested_action = Column(Text, nullable=False)
    related_transaction_ids = Column(Text, nullable=False, default="[]")
    anomaly_score = Column(Float, nullable=True)
    metadata_json = Column(Text, nullable=False, default="{}")
    created_at = Column(DateTime, default=utc_now, nullable=False)


class InvestigationRecord(Base):
    __tablename__ = "investigations"

    id = Column(Integer, primary_key=True, index=True)
    investigation_id = Column(String(64), unique=True, nullable=False, index=True)
    detection_id = Column(String(64), nullable=False, index=True)
    detection_type = Column(String(32), nullable=False, index=True)
    status = Column(String(32), nullable=False)
    report_json = Column(Text, nullable=False)
    audit_json = Column(Text, nullable=False, default="[]")
    created_at = Column(DateTime, default=utc_now, nullable=False)
