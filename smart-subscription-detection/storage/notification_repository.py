"""Local JSON repository for single-user notification preferences and history."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from config.settings import settings

_LOCK = threading.Lock()


class NotificationRepository:
    """Thread-safe local JSON store for preferences and duplicate-safe alert history."""

    def __init__(self, store_dir: Optional[Path] = None) -> None:
        self.store_dir = Path(store_dir) if store_dir is not None else settings.store_dir
        self.store_dir.mkdir(parents=True, exist_ok=True)
        self._prefs_file = self.store_dir / "notification_preferences.json"
        self._history_file = self.store_dir / "notification_history.json"

    def _write_json(self, path: Path, payload: Dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_suffix(".tmp")
        with tmp_path.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        tmp_path.replace(path)

    def _read_json(self, path: Path) -> Optional[Dict[str, Any]]:
        if not path.exists():
            return None
        try:
            with path.open("r", encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, json.JSONDecodeError):
            return None

    def get_preferences(self) -> Dict[str, Any]:
        with _LOCK:
            data = self._read_json(self._prefs_file)
            if isinstance(data, dict):
                return data
            return {
                "enabled": True,
                "mobile_number": None,
                "whatsapp_number": None,
                "sms_enabled": True,
                "whatsapp_enabled": True,
                "remind_3_days_before": True,
                "remind_1_day_before": True,
                "remind_on_due_date": True,
                "timezone": "Asia/Kolkata",
                "updated_at": None,
            }

    def save_preferences(self, prefs: Dict[str, Any]) -> Dict[str, Any]:
        with _LOCK:
            payload = dict(prefs)
            payload["updated_at"] = datetime.now(timezone.utc).isoformat()
            self._write_json(self._prefs_file, payload)
            return payload

    def get_history(self, limit: int = 200) -> List[Dict[str, Any]]:
        with _LOCK:
            data = self._read_json(self._history_file)
            records = list((data or {}).get("records") or [])
            records.sort(key=lambda r: str(r.get("created_at") or ""), reverse=True)
            return records[:limit]

    def append_record(self, record: Dict[str, Any]) -> Dict[str, Any]:
        with _LOCK:
            data = self._read_json(self._history_file) or {"records": []}
            records = list(data.get("records") or [])
            records.append(dict(record))
            # Keep history bounded at 1000 entries for local MVP hygiene
            if len(records) > 1000:
                records = records[-1000:]
            self._write_json(self._history_file, {"records": records})
            return record

    def has_duplicate(
        self,
        *,
        merchant: str,
        channel: str,
        reminder_date: str,
        expected_due_date: Optional[str] = None,
    ) -> bool:
        """Prevent duplicate alerts for the same subscription, channel, and reminder date."""
        merchant_key = merchant.strip().upper()
        channel_key = channel.strip().lower()
        with _LOCK:
            data = self._read_json(self._history_file) or {"records": []}
            for rec in data.get("records") or []:
                if rec.get("is_test"):
                    continue
                if rec.get("status") not in {"sent", "delivered"}:
                    continue
                if (
                    str(rec.get("merchant") or "").strip().upper() == merchant_key
                    and str(rec.get("channel") or "").strip().lower() == channel_key
                    and str(rec.get("reminder_date") or "").strip() == reminder_date
                    and (
                        expected_due_date is None
                        or str(rec.get("expected_due_date") or "").strip() == expected_due_date
                    )
                ):
                    return True
            return False

    def clear(self) -> None:
        with _LOCK:
            if self._prefs_file.exists():
                self._prefs_file.unlink()
            if self._history_file.exists():
                self._history_file.unlink()


default_notification_repository = NotificationRepository()


def get_notification_repository() -> NotificationRepository:
    return default_notification_repository
