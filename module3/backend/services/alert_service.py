"""
Orchestrates all detection engines, assigns alert IDs, persists analysis runs,
updates transaction review statuses, and builds dashboard summary & chart data.
"""

from collections import defaultdict
from datetime import datetime, timezone
import json
import uuid
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from config import DEFAULT_CURRENCY, SEVERITY_THRESHOLDS
from database.models import AlertRecord, AnalysisRun, TransactionRecord
from services.anomaly_detector import detect_anomalies
from services.duplicate_detector import detect_duplicate_payments
from services.price_detector import detect_price_increases


def _tx_to_dict(record: TransactionRecord) -> Dict[str, Any]:
    return {
        "id": record.id,
        "transaction_id": record.transaction_id,
        "merchant": record.merchant,
        "raw_merchant": record.raw_merchant,
        "amount": record.amount,
        "currency": record.currency,
        "date": record.date,
        "category": record.category,
        "payment_method": record.payment_method,
        "description": record.description,
        "status": record.status,
    }


def _alert_record_to_dict(record: AlertRecord) -> Dict[str, Any]:
    try:
        related_ids = json.loads(record.related_transaction_ids or "[]")
    except json.JSONDecodeError:
        related_ids = []
    try:
        metadata = json.loads(record.metadata_json or "{}")
    except json.JSONDecodeError:
        metadata = {}

    return {
        "alert_id": record.alert_id,
        "run_id": record.run_id,
        "merchant": record.merchant,
        "category": record.category,
        "previous_amount": record.previous_amount,
        "current_amount": record.current_amount,
        "increase_amount": record.increase_amount,
        "percentage_change": record.percentage_change,
        "transaction_date": record.transaction_date,
        "severity": record.severity,
        "reason": record.reason,
        "suggested_action": record.suggested_action,
        "related_transaction_ids": related_ids,
        "anomaly_score": record.anomaly_score,
        "metadata": metadata,
        "created_at": record.created_at,
    }


def run_full_analysis(
    db: Session,
    thresholds: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Execute all 3 detectors on stored transactions, persist alerts and run summary,
    and update per-transaction status indicators in SQLite.
    """
    tx_records = (
        db.query(TransactionRecord)
        .order_by(TransactionRecord.date.asc(), TransactionRecord.transaction_id.asc())
        .all()
    )

    if not tx_records:
        return {
            "run_id": "",
            "total_transactions_analyzed": 0,
            "total_alerts_detected": 0,
            "price_increases_detected": 0,
            "possible_duplicates_detected": 0,
            "anomalies_detected": 0,
            "alerts": [],
            "message": "No transactions found to analyze. Please upload a CSV file first.",
        }

    cfg = thresholds or SEVERITY_THRESHOLDS
    tx_dicts = [_tx_to_dict(r) for r in tx_records]

    price_alerts = detect_price_increases(tx_dicts, thresholds=cfg.get("price_increase"))
    duplicate_alerts = detect_duplicate_payments(tx_dicts, thresholds=cfg.get("duplicate_payment"))
    anomaly_alerts = detect_anomalies(tx_dicts, thresholds=cfg.get("anomaly"))

    combined_alerts = price_alerts + duplicate_alerts + anomaly_alerts
    # Sort alerts by severity (High > Medium > Low), then date descending
    severity_rank = {"High": 0, "Medium": 1, "Low": 2}
    combined_alerts.sort(
        key=lambda a: (severity_rank.get(a["severity"], 3), a["transaction_date"]),
        reverse=False,
    )
    # Within same severity, newest date first
    combined_alerts.sort(
        key=lambda a: (
            severity_rank.get(a["severity"], 3),
            -int(a["transaction_date"].replace("-", "")) if a["transaction_date"].replace("-", "").isdigit() else 0,
        )
    )

    run_id = f"RUN-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"

    # Replace active alerts with latest run's alerts while keeping analysis_runs history
    db.query(AlertRecord).delete()

    tx_status_map: Dict[str, List[str]] = defaultdict(list)
    persisted_alerts: List[AlertRecord] = []

    for idx, alert in enumerate(combined_alerts, start=1):
        alert_id = f"ALT-{idx:04d}"
        related_ids = alert.get("related_transaction_ids", [])

        # Map status back to the transaction(s) causing the flag
        if alert["category"] == "Price Increase" and len(related_ids) >= 2:
            tx_status_map[related_ids[-1]].append("Price Increase")
        elif alert["category"] == "Possible Duplicate":
            for tid in related_ids:
                tx_status_map[tid].append("Possible Duplicate")
        elif alert["category"] == "Potential Anomaly":
            for tid in related_ids:
                tx_status_map[tid].append("Anomaly Review")

        record = AlertRecord(
            alert_id=alert_id,
            run_id=run_id,
            merchant=alert["merchant"],
            category=alert["category"],
            previous_amount=alert.get("previous_amount"),
            current_amount=alert["current_amount"],
            increase_amount=alert.get("increase_amount"),
            percentage_change=alert.get("percentage_change"),
            transaction_date=alert["transaction_date"],
            severity=alert["severity"],
            reason=alert["reason"],
            suggested_action=alert["suggested_action"],
            related_transaction_ids=json.dumps(related_ids),
            anomaly_score=alert.get("anomaly_score"),
            metadata_json=json.dumps(alert.get("metadata", {})),
        )
        db.add(record)
        persisted_alerts.append(record)

    # Update transaction statuses
    for tx_rec in tx_records:
        flags = tx_status_map.get(tx_rec.transaction_id)
        if not flags:
            tx_rec.status = "Normal"
        elif "Anomaly Review" in flags:
            tx_rec.status = "Anomaly Review"
        elif "Possible Duplicate" in flags:
            tx_rec.status = "Possible Duplicate"
        else:
            tx_rec.status = "Price Increase"

    run_record = AnalysisRun(
        run_id=run_id,
        total_transactions=len(tx_records),
        total_alerts=len(combined_alerts),
        price_increase_count=len(price_alerts),
        duplicate_count=len(duplicate_alerts),
        anomaly_count=len(anomaly_alerts),
    )
    db.add(run_record)
    db.commit()

    for record in persisted_alerts:
        db.refresh(record)

    return {
        "run_id": run_id,
        "total_transactions_analyzed": len(tx_records),
        "total_alerts_detected": len(combined_alerts),
        "price_increases_detected": len(price_alerts),
        "possible_duplicates_detected": len(duplicate_alerts),
        "anomalies_detected": len(anomaly_alerts),
        "alerts": [_alert_record_to_dict(r) for r in persisted_alerts],
        "message": (
            f"Analyzed {len(tx_records)} transactions and detected {len(combined_alerts)} alert(s)."
        ),
    }


def get_stored_alerts(
    db: Session,
    category: Optional[str] = None,
    severity: Optional[str] = None,
    merchant: Optional[str] = None,
    search: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Query alerts from SQLite with optional filters."""
    query = db.query(AlertRecord)
    if category and category != "All":
        query = query.filter(AlertRecord.category == category)
    if severity and severity != "All":
        query = query.filter(AlertRecord.severity == severity)
    if merchant and merchant != "All":
        query = query.filter(AlertRecord.merchant == merchant)
    if search:
        like_pat = f"%{search.strip()}%"
        query = query.filter(
            (AlertRecord.merchant.ilike(like_pat))
            | (AlertRecord.reason.ilike(like_pat))
            | (AlertRecord.alert_id.ilike(like_pat))
        )
    if start_date:
        query = query.filter(AlertRecord.transaction_date >= start_date)
    if end_date:
        query = query.filter(AlertRecord.transaction_date <= end_date)

    records = query.order_by(AlertRecord.id.asc()).all()
    return [_alert_record_to_dict(r) for r in records]


def build_dashboard_summary(db: Session) -> Dict[str, Any]:
    """Compute real-time summary metrics and chart datasets from SQLite."""
    tx_records = (
        db.query(TransactionRecord)
        .order_by(TransactionRecord.date.asc(), TransactionRecord.transaction_id.asc())
        .all()
    )
    alert_records = db.query(AlertRecord).all()
    latest_run = db.query(AnalysisRun).order_by(AnalysisRun.id.desc()).first()

    price_count = sum(1 for a in alert_records if a.category == "Price Increase")
    dup_count = sum(1 for a in alert_records if a.category == "Possible Duplicate")
    anom_count = sum(1 for a in alert_records if a.category == "Potential Anomaly")

    total_spend = round(sum(t.amount for t in tx_records), 2)
    currency = tx_records[0].currency if tx_records else DEFAULT_CURRENCY

    # 1. Monthly recurring payment trends
    monthly_map: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"total_amount": 0.0, "transaction_count": 0})
    for t in tx_records:
        month_key = t.date[:7]
        monthly_map[month_key]["total_amount"] += t.amount
        monthly_map[month_key]["transaction_count"] += 1

    monthly_trends = [
        {
            "month": month,
            "total_amount": round(vals["total_amount"], 2),
            "transaction_count": vals["transaction_count"],
        }
        for month, vals in sorted(monthly_map.items())
    ]

    # 2. Merchant-wise spending
    merchant_map: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"total_amount": 0.0, "count": 0})
    for t in tx_records:
        merchant_map[t.merchant]["total_amount"] += t.amount
        merchant_map[t.merchant]["count"] += 1

    merchant_spending = [
        {
            "merchant": m,
            "total_amount": round(vals["total_amount"], 2),
            "transaction_count": vals["count"],
            "average_amount": round(vals["total_amount"] / vals["count"], 2),
        }
        for m, vals in sorted(merchant_map.items(), key=lambda x: x[1]["total_amount"], reverse=True)
    ]

    # 3. Subscription amount history (pivot by date across top recurring merchants)
    recurring_merchants = [
        m for m, vals in sorted(merchant_map.items(), key=lambda x: x[1]["count"], reverse=True)
        if vals["count"] >= 2
    ][:6]

    # Group by month-year or exact date for clean multi-line series
    history_by_date: Dict[str, Dict[str, Any]] = {}
    for t in tx_records:
        if t.merchant not in recurring_merchants:
            continue
        date_key = t.date
        if date_key not in history_by_date:
            history_by_date[date_key] = {"date": date_key}
        history_by_date[date_key][t.merchant] = round(t.amount, 2)

    subscription_history = [history_by_date[d] for d in sorted(history_by_date.keys())]

    # 4. Alert category distribution
    alert_distribution = [
        {"category": "Price Increase", "count": price_count},
        {"category": "Possible Duplicate", "count": dup_count},
        {"category": "Potential Anomaly", "count": anom_count},
    ]

    return {
        "summary": {
            "total_transactions_analyzed": latest_run.total_transactions if latest_run else 0,
            "total_stored_transactions": len(tx_records),
            "total_alerts_detected": len(alert_records),
            "price_increases_detected": price_count,
            "possible_duplicates_detected": dup_count,
            "anomalies_detected": anom_count,
            "total_spend": total_spend,
            "currency": currency,
            "last_analyzed_at": latest_run.created_at if latest_run else None,
        },
        "subscription_history": subscription_history,
        "subscription_merchants": recurring_merchants,
        "monthly_trends": monthly_trends,
        "alert_distribution": alert_distribution,
        "merchant_spending": merchant_spending,
        "severity_thresholds": SEVERITY_THRESHOLDS,
    }
