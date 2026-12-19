"""APScheduler background job checking upcoming subscription reminders (Asia/Kolkata)."""

from __future__ import annotations

import logging
from typing import Optional
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from config.settings import settings
from services.notification_service import NotificationService
from storage.notification_repository import default_notification_repository
from storage.repository import default_repository

logger = logging.getLogger("smart_subscription_detection.scheduler")

JOB_ID = "subscription_reminder_check"


class ReminderScheduler:
    """Manages periodic background reminder checks in Asia/Kolkata timezone."""

    def __init__(self, notification_service: Optional[NotificationService] = None) -> None:
        self._service = notification_service or NotificationService(
            notif_repo=default_notification_repository,
            tx_repo=default_repository,
        )
        self._scheduler: Optional[BackgroundScheduler] = None

    @property
    def is_running(self) -> bool:
        return bool(self._scheduler and self._scheduler.running)

    @property
    def next_run_iso(self) -> Optional[str]:
        if not self.is_running or self._scheduler is None:
            return None
        job = self._scheduler.get_job(JOB_ID)
        if job and job.next_run_time:
            return job.next_run_time.isoformat()
        return None

    def _run_job(self) -> None:
        try:
            summary = self._service.check_and_send_reminders()
            logger.info(
                "Scheduled reminder check completed: checked=%d sent=%d failed=%d skipped=%d",
                summary["checked_subscriptions"],
                summary["sent_count"],
                summary["failed_count"],
                summary["skipped_count"],
            )
        except Exception as exc:
            logger.error("Scheduled reminder check failed: %s", type(exc).__name__)

    def start(self) -> None:
        if not settings.enable_reminder_scheduler or self.is_running:
            return
        tz = ZoneInfo(settings.notification_timezone)
        self._scheduler = BackgroundScheduler(timezone=tz)
        self._scheduler.add_job(
            self._run_job,
            trigger=IntervalTrigger(minutes=settings.notification_check_interval_minutes, timezone=tz),
            id=JOB_ID,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        self._scheduler.start()
        logger.info(
            "ReminderScheduler started (tz=%s, interval=%d min)",
            settings.notification_timezone,
            settings.notification_check_interval_minutes,
        )

    def stop(self) -> None:
        if self._scheduler and self._scheduler.running:
            self._scheduler.shutdown(wait=False)
            logger.info("ReminderScheduler stopped.")


default_scheduler = ReminderScheduler()
