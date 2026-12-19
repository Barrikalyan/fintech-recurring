"""
Routes for exporting alerts and transaction history as CSV or PDF reports.
"""

import csv
import io
import json
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response, StreamingResponse
from fpdf import FPDF
from sqlalchemy.orm import Session

from database.db import get_db
from database.models import AlertRecord, TransactionRecord
from services.alert_service import build_dashboard_summary

router = APIRouter(prefix="/api/reports", tags=["Reports & Exports"])


def _safe_latin1(text: str) -> str:
    """Sanitize text for the built-in PDF Helvetica font and constrain line length."""
    value = str(text).replace("₹", "INR ")
    value = value.replace("\u2013", "-").replace("\u2014", "-")
    value = value.replace("\u2018", "'").replace("\u2019", "'")
    value = value.replace("\u201c", '"').replace("\u201d", '"')
    value = value.encode("latin-1", errors="replace").decode("latin-1")
    value = "".join(char if char.isprintable() else " " for char in value)
    # Long merchant descriptions or IDs can create an unbreakable word.
    return " ".join(value.split())


def _generate_pdf_report(db: Session) -> bytes:
    summary_data = build_dashboard_summary(db)
    summary = summary_data["summary"]
    alerts = db.query(AlertRecord).order_by(AlertRecord.id.asc()).all()

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "Module 3: Price Increase & Anomaly Detection Report", ln=True)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, "AI-Powered Recurring Payment and E-Mandate Management Agent", ln=True)
    pdf.ln(4)

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "Executive Summary", ln=True)
    pdf.set_font("Helvetica", "", 10)
    lines = [
        f"Total Stored Transactions: {summary['total_stored_transactions']}",
        f"Total Transactions Analyzed: {summary['total_transactions_analyzed']}",
        f"Total Alerts Detected: {summary['total_alerts_detected']}",
        f"  - Subscription Price Increases: {summary['price_increases_detected']}",
        f"  - Possible Duplicate Payments: {summary['possible_duplicates_detected']}",
        f"  - Potential Anomalies (For Review): {summary['anomalies_detected']}",
        f"Total Spend Tracked: {summary['currency']} {summary['total_spend']:,.2f}",
    ]
    for line in lines:
        pdf.cell(0, 6, _safe_latin1(line), ln=True)

    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, f"Detected Alerts ({len(alerts)})", ln=True)

    if not alerts:
        pdf.set_font("Helvetica", "I", 10)
        pdf.cell(0, 7, "No alerts detected in the latest analysis run.", ln=True)
    else:
        for a in alerts:
            pdf.set_font("Helvetica", "B", 10)
            header = f"[{a.severity.upper()}] {a.alert_id} - {a.merchant} ({a.category}) | {a.transaction_date}"
            pdf.multi_cell(0, 6, _safe_latin1(header))
            pdf.set_font("Helvetica", "", 9)
            pdf.write(5, _safe_latin1(f"Reason: {a.reason}"))
            pdf.ln(7)
            pdf.write(5, _safe_latin1(f"Suggested Action: {a.suggested_action}"))
            pdf.ln(2)

    output = pdf.output()
    return bytes(output)


@router.get("/export")
def export_report(
    format: str = Query(default="csv", pattern="^(csv|pdf)$"),
    report_type: str = Query(default="alerts", pattern="^(alerts|transactions)$"),
    db: Session = Depends(get_db),
):
    """
    Export detected alerts or transaction history as CSV,
    or export a formatted summary & alerts report as PDF.
    """
    if format == "pdf":
        pdf_bytes = _generate_pdf_report(db)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="module3_analysis_report.pdf"'},
        )

    output = io.StringIO()
    writer = csv.writer(output)

    if report_type == "alerts":
        alerts = db.query(AlertRecord).order_by(AlertRecord.id.asc()).all()
        writer.writerow([
            "alert_id",
            "merchant",
            "category",
            "severity",
            "previous_amount",
            "current_amount",
            "increase_amount",
            "percentage_change",
            "transaction_date",
            "anomaly_score",
            "related_transaction_ids",
            "reason",
            "suggested_action",
        ])
        for a in alerts:
            try:
                related = ", ".join(json.loads(a.related_transaction_ids or "[]"))
            except json.JSONDecodeError:
                related = a.related_transaction_ids or ""
            writer.writerow([
                a.alert_id,
                a.merchant,
                a.category,
                a.severity,
                a.previous_amount if a.previous_amount is not None else "",
                a.current_amount,
                a.increase_amount if a.increase_amount is not None else "",
                a.percentage_change if a.percentage_change is not None else "",
                a.transaction_date,
                a.anomaly_score if a.anomaly_score is not None else "",
                related,
                a.reason,
                a.suggested_action,
            ])
        filename = "module3_alerts_report.csv"
    elif report_type == "transactions":
        txns = (
            db.query(TransactionRecord)
            .order_by(TransactionRecord.date.desc(), TransactionRecord.transaction_id.asc())
            .all()
        )
        writer.writerow([
            "transaction_id",
            "merchant",
            "raw_merchant",
            "amount",
            "currency",
            "date",
            "category",
            "payment_method",
            "description",
            "status",
        ])
        for t in txns:
            writer.writerow([
                t.transaction_id,
                t.merchant,
                t.raw_merchant,
                t.amount,
                t.currency,
                t.date,
                t.category or "",
                t.payment_method or "",
                t.description or "",
                t.status,
            ])
        filename = "module3_transaction_history.csv"
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid report_type. Choose 'alerts' or 'transactions'.",
        )

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
