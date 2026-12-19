"""Application configuration for smart-subscription-detection.

All thresholds and tolerances are centralized here so the engine can be
tuned without modifying core detection logic. Settings can be overridden
via environment variables for seamless integration into larger systems.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Set


BASE_DIR = Path(__file__).resolve().parent.parent


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class FrequencyRule:
    """Configurable interval rule for a recurring billing cadence."""

    name: str
    expected_days: int
    min_days: int
    max_days: int
    periods_per_year: float
    expected_months: int | None = None
    day_of_month_tolerance: int = 0


def default_frequency_rules() -> Dict[str, FrequencyRule]:
    return {
        "weekly": FrequencyRule(
            name="weekly",
            expected_days=7,
            min_days=5,
            max_days=9,
            periods_per_year=52.0,
        ),
        "biweekly": FrequencyRule(
            name="biweekly",
            expected_days=14,
            min_days=11,
            max_days=17,
            periods_per_year=26.0,
        ),
        "monthly": FrequencyRule(
            name="monthly",
            expected_days=30,
            min_days=25,
            max_days=35,
            periods_per_year=12.0,
            expected_months=1,
            day_of_month_tolerance=5,
        ),
        "quarterly": FrequencyRule(
            name="quarterly",
            expected_days=91,
            min_days=80,
            max_days=100,
            periods_per_year=4.0,
            expected_months=3,
            day_of_month_tolerance=7,
        ),
        "half_yearly": FrequencyRule(
            name="half_yearly",
            expected_days=182,
            min_days=165,
            max_days=200,
            periods_per_year=2.0,
            expected_months=6,
            day_of_month_tolerance=10,
        ),
        "yearly": FrequencyRule(
            name="yearly",
            expected_days=365,
            min_days=350,
            max_days=380,
            periods_per_year=1.0,
            expected_months=12,
            day_of_month_tolerance=10,
        ),
    }


@dataclass(frozen=True)
class Settings:
    """Central configuration for the subscription detection service."""

    app_name: str = "smart-subscription-detection"
    app_title: str = "Smart Subscription Detection Engine"
    app_version: str = "1.0.0"
    app_description: str = (
        "Module 2: Intelligent Recurring Payment and Subscription Detection Engine. "
        "Analyzes bank transaction CSVs to normalize merchants, detect recurring cadences, "
        "identify price changes, compute heuristic confidence scores, and calculate recurring expenses."
    )

    # Security & upload limits
    max_upload_size_bytes: int = int(os.getenv("MAX_UPLOAD_SIZE_BYTES", str(5 * 1024 * 1024)))
    allowed_extensions: Set[str] = field(default_factory=lambda: {".csv"})
    allowed_content_types: Set[str] = field(
        default_factory=lambda: {
            "text/csv",
            "application/csv",
            "application/vnd.ms-excel",
            "text/plain",
            "application/octet-stream",
        }
    )
    require_explicit_consent: bool = _env_bool("REQUIRE_EXPLICIT_CONSENT", True)
    log_sensitive_data: bool = False  # Never log raw descriptions, amounts, or references

    # Currency default
    default_currency: str = os.getenv("DEFAULT_CURRENCY", "INR")

    # Merchant normalization thresholds (0-100 RapidFuzz scale)
    merchant_alias_threshold: float = _env_float("MERCHANT_ALIAS_THRESHOLD", 85.0)
    merchant_similarity_threshold: float = _env_float("MERCHANT_SIMILARITY_THRESHOLD", 82.0)

    # Recurring cadence detection
    min_interval_consistency_ratio: float = _env_float("MIN_INTERVAL_CONSISTENCY_RATIO", 0.75)
    frequency_rules: Dict[str, FrequencyRule] = field(default_factory=default_frequency_rules)

    # Price change & variability thresholds
    amount_stable_tolerance_pct: float = _env_float("AMOUNT_STABLE_TOLERANCE_PCT", 2.0)
    amount_variable_cv_threshold: float = _env_float("AMOUNT_VARIABLE_CV_THRESHOLD", 0.15)

    # Local persistence paths (swappable for PostgreSQL via repository interface)
    data_dir: Path = BASE_DIR / "data"
    store_dir: Path = Path(os.getenv("STORE_DIR", str(BASE_DIR / "data" / "store")))
    cors_origins: tuple[str, ...] = ("*",)


settings = Settings()
