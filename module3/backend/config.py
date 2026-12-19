"""
Configuration and severity threshold definitions for Module 3:
Price Increase and Anomaly Detection.
"""

from pathlib import Path
import os
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"sqlite:///{(DATA_DIR / 'module3.db').as_posix()}",
)

DEFAULT_CURRENCY = "INR"
CURRENCY_SYMBOLS = {
    "INR": "₹",
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
}

# Configurable Alert Severity Thresholds
SEVERITY_THRESHOLDS = {
    "price_increase": {
        "high_pct": 30.0,       # >= 30% increase -> High
        "high_amount": 500.0,   # >= ₹500 increase -> High
        "medium_pct": 10.0,     # >= 10% increase -> Medium
        "medium_amount": 100.0, # >= ₹100 increase -> Medium
        # Anything lower -> Low
    },
    "duplicate_payment": {
        "high_count": 3,        # >= 3 matching transactions -> High
        "high_amount": 1000.0,  # >= ₹1000 duplicate charge -> High
        "medium_amount": 100.0, # >= ₹100 duplicate charge (2 matches) -> Medium
        # 2 matches < ₹100 -> Low
    },
    "anomaly": {
        "high_score": 0.75,     # Risk score >= 0.75 -> High
        "high_ratio": 3.0,      # >= 3.0x median -> High
        "medium_score": 0.50,   # Risk score >= 0.50 -> Medium
        "medium_ratio": 2.0,    # >= 2.0x median -> Medium
        # Otherwise -> Low
    },
}

# Maximum distance between two same-merchant, same-amount charges that may
# be considered a possible duplicate. Monthly/legitimate charges on different
# dates remain outside this window.
DUPLICATE_WINDOW_DAYS = 1

# Minimum rows needed before running Isolation Forest; smaller sets use rule-based fallback.
ANOMALY_MIN_SAMPLES_ML = 8
