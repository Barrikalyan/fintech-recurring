"""Due-date resolution service for single-user subscription alerts.

Consumes Module 4's prediction API when available so prediction logic is not
duplicated. Falls back safely to Module 2's already-detected next_expected_date
using calendar-aware advancement (handling month-end dates properly) when
Module 4 is offline or has not generated predictions yet.
"""

from __future__ import annotations

import calendar
import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import httpx

from config.settings import settings
from storage.repository import TransactionRepository

logger = logging.getLogger("smart_subscription_detection.due_dates")

SUPPORTED_FREQUENCIES = {"weekly", "biweekly", "monthly", "quarterly", "half_yearly", "yearly"}
MIN_RELIABLE_CONFIDENCE = 50.0


@dataclass(frozen=True)
class DueDateCandidate:
    merchant: str
    category: str
    frequency: str
    expected_due_date: date
    expected_amount: float
    currency: str
    amount_type: str
    confidence_score: Optional[float]
    prediction_source: str  # module4_api | module2_fallback


@dataclass(frozen=True)
class DueDateResolution:
    reference_date: date
    timezone: str
    prediction_source: str
    candidates: List[DueDateCandidate] = field(default_factory=list)
    skipped_unreliable_count: int = 0
    warnings: List[str] = field(default_factory=list)


def _add_calendar_months(base: date, months: int, anchor_day: Optional[int] = None) -> date:
    """Advance base date by exact calendar months with month-end clamping."""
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
    anchor_day: Optional[int] = None,
) -> Optional[date]:
    """Advance a date by frequency until it is >= reference_date (calendar-aware)."""
    freq = frequency.strip().lower()
    if freq not in SUPPORTED_FREQUENCIES:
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


def _parse_iso_date(raw: Any) -> Optional[date]:
    if not raw or not isinstance(raw, str):
        return None
    try:
        return date.fromisoformat(raw.strip()[:10])
    except ValueError:
        return None


def _is_month_end_series(dates: List[date]) -> bool:
    if len(dates) < 2:
        return False
    return all(d.day == calendar.monthrange(d.year, d.month)[1] for d in dates) and any(
        calendar.monthrange(d.year, d.month)[1] in (30, 31) for d in dates
    )


class DueDateService:
    """Fetches reliable upcoming expected due dates from Module 4 or Module 2."""

    def __init__(
        self,
        module4_base_url: Optional[str] = None,
        module4_user_id: Optional[str] = None,
        timeout_seconds: float = 4.0,
    ) -> None:
        self._module4_base_url = module4_base_url
        self._module4_user_id = module4_user_id
        self.timeout_seconds = timeout_seconds

    @property
    def module4_base_url(self) -> str:
        return (
            self._module4_base_url
            if self._module4_base_url is not None
            else settings.module4_base_url
        ).rstrip("/")

    @property
    def module4_user_id(self) -> str:
        return (
            self._module4_user_id
            if self._module4_user_id is not None
            else settings.module4_user_id
        )

    def _fetch_from_module4(self, reference_date: date) -> Optional[Tuple[List[DueDateCandidate], int]]:
        if not self.module4_base_url:
            return None
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                resp = client.get(
                    f"{self.module4_base_url}/predictions",
                    params={
                        "user_id": self.module4_user_id,
                        "include_insufficient": "true",
                    },
                    headers={"X-User-Id": self.module4_user_id},
                )
            if resp.status_code != 200:
                return None
            payload = resp.json()
        except (httpx.RequestError, ValueError):
            return None

        raw_preds = payload.get("predictions") or []
        candidates: List[DueDateCandidate] = []
        skipped = 0

        for p in raw_preds:
            freq = str(p.get("frequency") or "").strip().lower()
            pred_status = str(p.get("prediction_status") or "").strip().lower()
            conf = p.get("confidence_score")
            conf_val = float(conf) if conf is not None else None
            amt = p.get("predicted_amount")
            due = _parse_iso_date(p.get("predicted_next_payment_date"))

            # Never schedule reminders for insufficient/irregular/low-confidence predictions
            if (
                pred_status == "insufficient_evidence"
                or freq not in SUPPORTED_FREQUENCIES
                or due is None
                or amt is None
                or float(amt) <= 0
                or (conf_val is not None and conf_val < MIN_RELIABLE_CONFIDENCE)
            ):
                skipped += 1
                continue

            if due < reference_date:
                # Keep expected date reliable without falsely shifting if it's only slightly delayed
                skipped += 1
                continue

            candidates.append(
                DueDateCandidate(
                    merchant=str(p.get("merchant") or "UNKNOWN"),
                    category=str(p.get("category") or "Unknown"),
                    frequency=freq,
                    expected_due_date=due,
                    expected_amount=round(float(amt), 2),
                    currency=str(p.get("currency") or "INR"),
                    amount_type=str(p.get("amount_type") or "estimated"),
                    confidence_score=conf_val,
                    prediction_source="module4_api",
                )
            )

        candidates.sort(key=lambda c: (c.expected_due_date, c.merchant))
        return candidates, skipped

    def _fallback_from_module2(
        self,
        repo: TransactionRepository,
        reference_date: date,
    ) -> Tuple[List[DueDateCandidate], int]:
        subs = repo.get_detection_results() or []
        candidates: List[DueDateCandidate] = []
        skipped = 0

        for sub in subs:
            freq = str(sub.get("frequency") or "").strip().lower()
            classification = str(sub.get("classification") or "").strip().lower()
            tx_count = int(sub.get("transaction_count") or 0)
            conf = (sub.get("confidence") or {}).get("confidence_score")
            conf_val = float(conf) if conf is not None else None
            amt_info = sub.get("amount_analysis") or {}

            # Only reliable recurring candidates (skip insufficient evidence / irregular / <3 txns or low conf)
            if (
                not sub.get("is_recurring_candidate")
                or classification in {"insufficient_evidence", "not_confirmed"}
                or freq not in SUPPORTED_FREQUENCIES
                or tx_count < 3
                or (conf_val is not None and conf_val < MIN_RELIABLE_CONFIDENCE)
            ):
                skipped += 1
                continue

            base_due = _parse_iso_date(sub.get("next_expected_date"))
            if base_due is None:
                skipped += 1
                continue

            hist_dates = [
                d
                for d in (_parse_iso_date(s) for s in (sub.get("payment_dates") or []))
                if d is not None
            ]
            anchor_day = 31 if _is_month_end_series(hist_dates) else base_due.day
            next_due = advance_due_date(
                base_due,
                freq,
                reference_date=reference_date,
                anchor_day=anchor_day,
            )
            if next_due is None:
                skipped += 1
                continue

            price_status = str(amt_info.get("price_status") or "stable")
            if price_status == "variable":
                expected_amt = float(amt_info.get("average_amount") or amt_info.get("latest_amount") or 0.0)
                amount_type = "variable"
            elif price_status == "stable":
                expected_amt = float(amt_info.get("latest_amount") or 0.0)
                amount_type = "fixed"
            else:
                expected_amt = float(amt_info.get("latest_amount") or 0.0)
                amount_type = "estimated"

            if expected_amt <= 0:
                skipped += 1
                continue

            candidates.append(
                DueDateCandidate(
                    merchant=str(sub.get("merchant") or "UNKNOWN"),
                    category=str(sub.get("category") or "Unknown"),
                    frequency=freq,
                    expected_due_date=next_due,
                    expected_amount=round(expected_amt, 2),
                    currency=str(sub.get("currency") or "INR"),
                    amount_type=amount_type,
                    confidence_score=conf_val,
                    prediction_source="module2_fallback",
                )
            )

        candidates.sort(key=lambda c: (c.expected_due_date, c.merchant))
        return candidates, skipped

    def resolve_upcoming(
        self,
        repo: TransactionRepository,
        *,
        reference_date: Optional[date] = None,
        timezone_name: Optional[str] = None,
        prefer_module4: bool = True,
    ) -> DueDateResolution:
        tz_name = timezone_name or settings.notification_timezone
        tz = ZoneInfo(tz_name)
        ref = reference_date or datetime.now(tz).date()
        warnings: List[str] = []

        if prefer_module4:
            m4_res = self._fetch_from_module4(ref)
            if m4_res is not None:
                cands, skipped = m4_res
                return DueDateResolution(
                    reference_date=ref,
                    timezone=tz_name,
                    prediction_source="module4_api",
                    candidates=cands,
                    skipped_unreliable_count=skipped,
                    warnings=warnings,
                )
            warnings.append(
                "Module 4 predictions were unavailable; used Module 2 detected expected due dates."
            )

        cands, skipped = self._fallback_from_module2(repo, ref)
        return DueDateResolution(
            reference_date=ref,
            timezone=tz_name,
            prediction_source="module2_fallback",
            candidates=cands,
            skipped_unreliable_count=skipped,
            warnings=warnings,
        )
