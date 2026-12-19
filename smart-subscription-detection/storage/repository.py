"""Repository abstraction for persisting processed transactions and detection results.

Uses local JSON file storage for the standalone hackathon MVP while preserving
a clean repository contract so a PostgreSQL implementation (e.g. SQLAlchemy)
can be substituted later without changing routes or business logic.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from config.settings import settings
from services.transaction_processor import TransactionProcessingResult


class TransactionRepository(ABC):
    """Abstract persistence contract (swappable for PostgreSQL)."""

    @abstractmethod
    def save_upload(self, result: TransactionProcessingResult) -> Dict[str, Any]:
        """Persist processed transaction records, invalid records, and metadata."""

    @abstractmethod
    def get_transactions(self) -> List[Dict[str, Any]]:
        """Retrieve all stored processed transaction records."""

    @abstractmethod
    def get_invalid_records(self) -> List[Dict[str, Any]]:
        """Retrieve rejected invalid records from the latest upload."""

    @abstractmethod
    def get_upload_metadata(self) -> Optional[Dict[str, Any]]:
        """Retrieve metadata about the latest uploaded dataset."""

    @abstractmethod
    def save_detection_results(
        self,
        candidates: List[Dict[str, Any]],
        summary: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Persist the latest subscription detection run and expense summary."""

    @abstractmethod
    def get_detection_results(self) -> Optional[List[Dict[str, Any]]]:
        """Retrieve stored detection candidates, or None if not yet executed."""

    @abstractmethod
    def get_detection_summary(self) -> Optional[Dict[str, Any]]:
        """Retrieve stored expense summary, or None if not yet executed."""

    @abstractmethod
    def get_detection_metadata(self) -> Optional[Dict[str, Any]]:
        """Retrieve metadata about the latest detection run."""

    @abstractmethod
    def clear(self) -> None:
        """Remove all persisted data (useful for tests or resets)."""


class LocalJSONRepository(TransactionRepository):
    """Simple local JSON-backed repository for MVP development and local demos."""

    def __init__(self, store_dir: Optional[Path] = None) -> None:
        self.store_dir = Path(store_dir) if store_dir is not None else settings.store_dir
        self.store_dir.mkdir(parents=True, exist_ok=True)
        self._transactions_file = self.store_dir / "transactions.json"
        self._detection_file = self.store_dir / "detections.json"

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

    def save_upload(self, result: TransactionProcessingResult) -> Dict[str, Any]:
        timestamp = datetime.now(timezone.utc).isoformat()
        metadata = {
            "filename": result.filename,
            "uploaded_at": timestamp,
            "total_rows": result.total_rows,
            "valid_count": result.valid_count,
            "invalid_count": result.invalid_count,
            "duplicate_count": result.duplicate_count,
            "credit_count": result.credit_count,
            "refund_count": result.refund_count,
            "debit_count": result.debit_count,
            "total_debit_rows": result.total_debit_rows,
            "columns_mapped": result.columns_mapped,
            "warnings": result.warnings,
        }
        payload = {
            "metadata": metadata,
            "transactions": [t.to_dict() for t in result.transactions],
            "invalid_records": [r.to_dict() for r in result.invalid_records],
        }
        self._write_json(self._transactions_file, payload)

        # Invalidate stale detection results whenever a new CSV is uploaded
        if self._detection_file.exists():
            self._detection_file.unlink()

        return metadata

    def get_transactions(self) -> List[Dict[str, Any]]:
        data = self._read_json(self._transactions_file)
        if not data:
            return []
        return list(data.get("transactions", []))

    def get_invalid_records(self) -> List[Dict[str, Any]]:
        data = self._read_json(self._transactions_file)
        if not data:
            return []
        return list(data.get("invalid_records", []))

    def get_upload_metadata(self) -> Optional[Dict[str, Any]]:
        data = self._read_json(self._transactions_file)
        if not data:
            return None
        return data.get("metadata")

    def save_detection_results(
        self,
        candidates: List[Dict[str, Any]],
        summary: Dict[str, Any],
    ) -> Dict[str, Any]:
        timestamp = datetime.now(timezone.utc).isoformat()
        metadata = {
            "detected_at": timestamp,
            "total_merchant_groups": len(candidates),
            "recurring_candidates_count": sum(1 for c in candidates if c["is_recurring_candidate"]),
            "confirmed_recurring_count": sum(1 for c in candidates if c["is_confirmed_recurring"]),
        }
        payload = {
            "metadata": metadata,
            "candidates": candidates,
            "summary": summary,
        }
        self._write_json(self._detection_file, payload)
        return metadata

    def get_detection_results(self) -> Optional[List[Dict[str, Any]]]:
        data = self._read_json(self._detection_file)
        if not data:
            return None
        return list(data.get("candidates", []))

    def get_detection_summary(self) -> Optional[Dict[str, Any]]:
        data = self._read_json(self._detection_file)
        if not data:
            return None
        return data.get("summary")

    def get_detection_metadata(self) -> Optional[Dict[str, Any]]:
        data = self._read_json(self._detection_file)
        if not data:
            return None
        return data.get("metadata")

    def clear(self) -> None:
        if self._transactions_file.exists():
            self._transactions_file.unlink()
        if self._detection_file.exists():
            self._detection_file.unlink()


# Shared default repository instance (override via FastAPI dependency injection in tests or Postgres mode)
default_repository = LocalJSONRepository()


def get_repository() -> TransactionRepository:
    """FastAPI dependency provider for the active TransactionRepository."""
    return default_repository
