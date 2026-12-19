"""Calendar-aware upcoming subscription payment prediction service."""

import calendar
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.services.subscription_service import run_user_subscription_detection

_SUPPORTED_FREQUENCIES = frozenset(
    {"weekly", "biweekly", "monthly", "quarterly", "half_yearly", "yearly"}
)
_DELAY_WINDOW_DAYS = 14


def _to_dec(value: Any) -> Decimal:
    return Decimal(str(value or "0")).quantize(Decimal("0.01"))


def _add_calendar_months(base: date, months: int, anchor_day: int | None = None) -> date:
    total_months = base.year * 12 + (base.month - 1) + months
    year, zero_month = divmod(total_months, 12)
    month = zero_month + 1
    last_day = calendar.monthrange(year, month)[1]
    desired = anchor_day if anchor_day is not None else base.day
    return date(year, month, min(desired, last_day))


def advance_due_date(
    start_date: date,
    frequency: str,
    *,
    reference_date: date,
    anchor_day: int | None = None,
) -> date | None:
    """Advance start_date by cadence until it is >= reference_date."""
    freq = frequency.strip().lower()
    if freq not in _SUPPORTED_FREQUENCIES:
        return None

    anchor = anchor_day if anchor_day is not None else start_date.day
    current = start_date
    guard = 0
    while current < reference_date and guard < 400:
        guard += 1
        if freq == "weekly":
            current = current + timedelta(days=7)
        elif freq == "biweekly":
            current = current + timedelta(days=14)
        elif freq == "monthly":
            current = _add_calendar_months(current, 1, anchor_day=anchor)
        elif freq == "quarterly":
            current = _add_calendar_months(current, 3, anchor_day=anchor)
        elif freq == "half_yearly":
            current = _add_calendar_months(current, 6, anchor_day=anchor)
        elif freq == "yearly":
            current = _add_calendar_months(current, 12, anchor_day=anchor)
    return current


def _parse_iso_date(raw: Any) -> date | None:
    if not raw or not isinstance(raw, str):
        return None
    try:
        return date.fromisoformat(raw.strip()[:10])
    except ValueError:
        return None


def get_user_upcoming_predictions(
    db: Session,
    user_id: UUID,
    *,
    days_ahead: int = 30,
    include_insufficient: bool = False,
    upload_id: UUID | None = None,
    reference_date: date | None = None,
    tz_name: str = "Asia/Kolkata",
) -> dict[str, Any]:
    """Compute upcoming renewal predictions from Module 3 recurring candidates."""
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("Asia/Kolkata")
        tz_name = "Asia/Kolkata"

    ref_date = reference_date or datetime.now(tz).date()
    detection = run_user_subscription_detection(db, user_id=user_id, upload_id=upload_id)
    candidates = detection["subscriptions"]

    items: list[dict[str, Any]] = []
    due_7_count = 0
    due_7_total = Decimal("0.00")
    due_30_count = 0
    due_30_total = Decimal("0.00")
    delayed_count = 0
    delayed_total = Decimal("0.00")
    monthly_outflow = Decimal("0.00")

    for sub in candidates:
        is_recurring = bool(sub.get("is_recurring_candidate"))
        if not is_recurring and not include_insufficient:
            continue

        freq = str(sub.get("frequency") or "irregular").lower()
        amt_info = sub.get("amount_analysis") or {}
        conf_info = sub.get("confidence") or {}
        payment_dates = sub.get("payment_dates") or []

        last_payment = _parse_iso_date(payment_dates[-1]) if payment_dates else None
        raw_next = _parse_iso_date(sub.get("next_expected_date"))

        latest_amt = _to_dec(amt_info.get("latest_amount"))
        min_amt = _to_dec(amt_info.get("min_amount") or latest_amt)
        max_amt = _to_dec(amt_info.get("max_amount") or latest_amt)
        monthly_eq = _to_dec(sub.get("estimated_monthly_equivalent"))

        price_status = str(amt_info.get("price_status") or "stable")
        if not is_recurring:
            amount_type = "unavailable"
        elif price_status == "variable":
            amount_type = "variable"
        elif price_status == "stable":
            amount_type = "fixed"
        else:
            amount_type = "estimated"

        predicted_due: date | None = None
        days_until: int | None = None
        status_label: str

        if not is_recurring or freq not in _SUPPORTED_FREQUENCIES:
            status_label = "insufficient_evidence"
        else:
            base_due = raw_next or last_payment
            if base_due is None:
                status_label = "insufficient_evidence"
            elif base_due < ref_date and (ref_date - base_due).days <= _DELAY_WINDOW_DAYS:
                predicted_due = base_due
                days_until = (base_due - ref_date).days
                status_label = "potentially_delayed"
                delayed_count += 1
                delayed_total += latest_amt
            else:
                anchor = last_payment.day if last_payment else base_due.day
                predicted_due = (
                    base_due
                    if base_due >= ref_date
                    else advance_due_date(base_due, freq, reference_date=ref_date, anchor_day=anchor)
                )
                if predicted_due is None:
                    status_label = "insufficient_evidence"
                else:
                    days_until = (predicted_due - ref_date).days
                    if days_until <= 7:
                        status_label = "due_within_7_days"
                        due_7_count += 1
                        due_7_total += latest_amt
                        due_30_count += 1
                        due_30_total += latest_amt
                    elif days_until <= days_ahead:
                        status_label = "due_within_30_days"
                        due_30_count += 1
                        due_30_total += latest_amt
                    else:
                        status_label = "due_later"

        if is_recurring:
            monthly_outflow += monthly_eq

        items.append(
            {
                "merchant": sub["merchant"],
                "category": sub.get("category") or "Unknown",
                "frequency": freq,
                "classification": sub.get("classification") or "not_confirmed",
                "confidence_score": float(conf_info.get("confidence_score") or 0.0),
                "last_payment_date": last_payment.isoformat() if last_payment else None,
                "predicted_due_date": predicted_due.isoformat() if predicted_due else None,
                "days_until": days_until,
                "status": status_label,
                "amount_type": amount_type,
                "expected_amount": latest_amt,
                "expected_amount_min": min_amt,
                "expected_amount_max": max_amt,
                "monthly_equivalent": monthly_eq,
                "interval_consistency_ratio": float(sub.get("interval_consistency_ratio") or 0.0),
                "average_interval_days": sub.get("average_interval_days"),
                "explanation": sub.get("explanation") or "",
                "explanation_source": "deterministic_fallback",
                "uncertainty_reasons": list(conf_info.get("uncertainty_reasons") or []),
            }
        )

    # Sort soonest due first, delayed right at top, insufficient at bottom
    items.sort(
        key=lambda row: (
            1 if row["predicted_due_date"] is None else 0,
            row["days_until"] if row["days_until"] is not None else 99999,
            row["merchant"],
        )
    )

    annual_outflow = (monthly_outflow * Decimal("12")).quantize(Decimal("0.01"))
    return {
        "reference_date": ref_date.isoformat(),
        "timezone": tz_name,
        "days_ahead": days_ahead,
        "total_tracked": len(items),
        "generated_at": datetime.now(tz).isoformat(),
        "analysis_source": "deterministic_fallback",
        "model_name": None,
        "commitments_summary": (
            f"For the upcoming 7-day and {days_ahead}-day periods, expected commitments are "
            f"₹{due_7_total:.2f} ({due_7_count} due) and ₹{due_30_total:.2f} ({due_30_count} due). "
            f"Estimated monthly recurring spend is ₹{monthly_outflow:.2f} "
            f"(₹{annual_outflow:.2f}/year), with {delayed_count} potentially delayed payment(s) "
            f"totaling ₹{delayed_total:.2f}."
        ),
        "summary": {
            "due_7_days_count": due_7_count,
            "due_7_days_total": due_7_total.quantize(Decimal("0.01")),
            "due_30_days_count": due_30_count,
            "due_30_days_total": due_30_total.quantize(Decimal("0.01")),
            "potentially_delayed_count": delayed_count,
            "potentially_delayed_total": delayed_total.quantize(Decimal("0.01")),
            "total_projected_monthly_outflow": monthly_outflow.quantize(Decimal("0.01")),
            "total_projected_annual_outflow": annual_outflow,
        },
        "predictions": items,
    }
