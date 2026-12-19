"""Adapter bridging Module 1 Neon transactions with module3's Price Increase, Isolation Forest Anomaly, and Duplicate detectors."""

from collections import Counter
from functools import lru_cache
import importlib.util
from pathlib import Path
import sys
from typing import Any, Callable
from uuid import UUID

from sqlalchemy.orm import Session

from app.services.transaction_service import get_user_transactions

_MODULE3_BACKEND_DIR = Path(__file__).resolve().parents[3] / "module3" / "backend"


def _load_py_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load module3 file: {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@lru_cache(maxsize=1)
def _load_detectors() -> tuple[Callable[..., Any], Callable[..., Any], Callable[..., Any]]:
    """Safely load module3 detector functions without polluting sys.modules['config']."""
    prev_config = sys.modules.get("config")
    try:
        m3_config = _load_py_module("module3_config", _MODULE3_BACKEND_DIR / "config.py")
        sys.modules["config"] = m3_config
        price_mod = _load_py_module(
            "module3_price_detector",
            _MODULE3_BACKEND_DIR / "services" / "price_detector.py",
        )
        anomaly_mod = _load_py_module(
            "module3_anomaly_detector",
            _MODULE3_BACKEND_DIR / "services" / "anomaly_detector.py",
        )
        dup_mod = _load_py_module(
            "module3_duplicate_detector",
            _MODULE3_BACKEND_DIR / "services" / "duplicate_detector.py",
        )
        return (
            price_mod.detect_price_increases,
            anomaly_mod.detect_anomalies,
            dup_mod.detect_duplicate_payments,
        )
    finally:
        if prev_config is None:
            sys.modules.pop("config", None)
        else:
            sys.modules["config"] = prev_config


def run_user_anomaly_detection(
    db: Session,
    user_id: UUID,
    *,
    upload_id: UUID | None = None,
) -> dict[str, Any]:
    """Run module3 price-increase, Isolation Forest anomaly, and duplicate detection for one user."""
    txns = get_user_transactions(db, user_id=user_id)
    if upload_id is not None:
        txns = [tx for tx in txns if tx.upload_id == upload_id]

    debit_records = [
        {
            "transaction_id": tx.reference_id or str(tx.id),
            "date": tx.transaction_date.isoformat(),
            "merchant": (tx.merchant_name or tx.description[:60]).strip(),
            "description": tx.description,
            "amount": float(tx.amount),
            "category": "Subscription",
            "currency": "INR",
        }
        for tx in txns
        if tx.transaction_type == "DEBIT"
    ]

    if not debit_records:
        return {
            "total_transactions_analyzed": 0,
            "summary": {
                "total_alerts": 0,
                "price_increases": 0,
                "anomalies": 0,
                "duplicate_payments": 0,
                "high_severity": 0,
                "medium_severity": 0,
                "low_severity": 0,
            },
            "price_increases": [],
            "anomalies": [],
            "duplicate_payments": [],
            "disclaimer": (
                "Findings indicate potential price changes, anomalies, or duplicates for your "
                "review — never confirmed fraud."
            ),
        }

    detect_price_increases, detect_anomalies, detect_duplicate_payments = _load_detectors()
    price_increases = detect_price_increases(debit_records)
    anomalies = detect_anomalies(debit_records)
    duplicate_payments = detect_duplicate_payments(debit_records)

    all_alerts = list(price_increases) + list(anomalies) + list(duplicate_payments)
    sev_counts = Counter(str(a.get("severity") or "Low") for a in all_alerts)

    return {
        "total_transactions_analyzed": len(debit_records),
        "summary": {
            "total_alerts": len(all_alerts),
            "price_increases": len(price_increases),
            "anomalies": len(anomalies),
            "duplicate_payments": len(duplicate_payments),
            "high_severity": sev_counts.get("High", 0),
            "medium_severity": sev_counts.get("Medium", 0),
            "low_severity": sev_counts.get("Low", 0),
        },
        "price_increases": price_increases,
        "anomalies": anomalies,
        "duplicate_payments": duplicate_payments,
        "disclaimer": (
            "Findings indicate potential price changes, anomalies, or duplicates for your "
            "review — never confirmed fraud."
        ),
    }
