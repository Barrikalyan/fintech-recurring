# Smart Subscription Detection Engine (`smart-subscription-detection`)

**Module 2** of **AI-Powered Recurring Payment and E-Mandate Management Agent**.

A standalone, FastAPI-based backend engine that ingests bank transaction CSVs, normalizes merchant narrations (handling slight naming differences via alias matching and RapidFuzz), identifies recurring payment cadences, detects price increases/decreases/variability, produces explainable rule-based heuristic confidence scores (0–100), and calculates recurring expenses with strict separation of estimates from actual historical spend.

No LLM or external paid API is required. Financial records are never sent to external services.

---

## Features

1. **Transaction Upload & Validation**
   - CSV format, extension, MIME, binary-payload, empty-file, and 5 MB size validation.
   - Required column validation with flexible bank header aliases (`transaction_date`/`date`/`txn_date`, `transaction_description`/`description`/`narration`, `transaction_amount`/`amount`, `transaction_type`/`type`/`dr_cr`, optional `transaction_reference`/`utr`/`currency`).
   - Strict date parsing (ISO `YYYY-MM-DD`, `DD/MM/YYYY`, `DD-MM-YYYY`, `DD-MMM-YYYY`, etc.) and currency-formatted amount validation.
   - Invalid rows are never silently dropped — they are returned with row numbers and exact validation errors.
   - Original uploaded values are preserved inside `original_data`.
   - Clean separation of debits, credits, and refunds/reversals (even mislabeled debit rows containing refund keywords).

2. **Intelligent Merchant Name Normalization**
   - Uppercase normalization, payment rail prefix stripping (`UPI/`, `RAZORPAY*`, `ACH/`, `AUTOPAY`, etc.), domain suffix stripping (`.COM`, `.IN`), punctuation cleanup, and whitespace normalization.
   - Curated alias dictionary covering Indian and global subscriptions, telecoms, utilities, fitness, and insurance.
   - Word-boundary matching and RapidFuzz similarity matching with configurable thresholds.
   - Safe unknown-merchant handling: unknown merchants are **never** forced into incorrect known brands and are clustered only against similar unknown descriptions (preserving distinct numbered outlets like `CAFE AROMA 1` vs `CAFE AROMA 2`).

3. **Recurring Payment Detection**
   - Supports **weekly**, **biweekly**, **monthly**, **quarterly**, **half-yearly**, **yearly**, **irregular**, and **one-time** patterns.
   - Calendar-month aware (correctly identifies month-end clamping such as `Jan 31 → Feb 28 → Mar 31`).
   - Classifications:
     - `1` transaction → `insufficient_evidence` (`one_time`)
     - `2` consistent transactions → `possible_recurring`
     - `3+` consistent transactions → `strong_recurring_candidate`
     - Irregular intervals → `not_confirmed` (`irregular`)
   - Supports variable-amount recurring bills without rejecting them.

4. **Subscription Price Change Detection**
   - Computes first, previous, latest, average, min, max, total historical spend, std dev, coefficient of variation, absolute difference, and percentage change.
   - Distinguishes `stable`, `price_increased`, `price_decreased`, `variable`, and `single_payment`.
   - Oscillating utility bills (e.g., BESCOM electricity) are classified as `variable`, **not** falsely flagged as confirmed price hikes.

5. **Explainable Heuristic Confidence Scoring (0–100)**
   - Transparent 5-factor breakdown:
     - Transaction count (max 25 pts)
     - Merchant matching quality (max 20 pts)
     - Payment interval consistency (max 25 pts)
     - Amount consistency (max 15 pts)
     - Historical pattern strength (max 15 pts)
   - Explicitly documented as a **rule-based heuristic**, not a statistically calibrated probability.
   - Includes `supporting_evidence` and `uncertainty_reasons`.

6. **Duplicate Transaction Detection**
   - Detects exact duplicates using `(date, normalized_raw_description, amount_2dp, transaction_reference)`.
   - Preserves legitimate multiple same-day payments when they carry different transaction references.

7. **Recurring Expense Calculation**
   - Normalizes recurring cadences to monthly equivalents:
     - Weekly: `(amount * 52) / 12`
     - Biweekly: `(amount * 26) / 12`
     - Monthly: `amount`
     - Quarterly: `amount / 3`
     - Half-yearly: `amount / 6`
     - Yearly: `amount / 12`
   - Fixed/step-changed subscriptions use `latest_amount`; variable recurring bills use `average_amount`.
   - Strictly excludes one-time, irregular, credit, refund, and duplicate transactions.
   - Clearly separates **forward-looking estimates** from **actual historical expenditure**.

8. **Human-Readable Explanations**
   - Deterministic, rule-based explanations for both detected subscriptions and rejected/unconfirmed merchant groups.

---

## Project Structure

```text
smart-subscription-detection/
├── main.py                         # FastAPI application entry point
├── requirements.txt                # Python dependencies
├── .gitignore
├── README.md
├── config/
│   ├── __init__.py
│   └── settings.py                 # Centralized thresholds & tolerances (env-overridable)
├── data/
│   └── sample_transactions.csv     # Realistic 89-row test dataset with edge cases
├── routes/
│   ├── __init__.py
│   ├── transaction_routes.py       # /transactions endpoints
│   └── subscription_routes.py      # /subscriptions endpoints
├── schemas/
│   ├── __init__.py
│   ├── transaction_schema.py       # Pydantic schemas for transactions
│   └── subscription_schema.py      # Pydantic schemas for detections & summary
├── services/
│   ├── __init__.py
│   ├── transaction_processor.py    # CSV validation, cleaning, dedup, credit/refund separation
│   ├── merchant_normalizer.py      # Alias dictionary + RapidFuzz + safe unknown handling
│   ├── subscription_detector.py    # Calendar-aware cadence detection & explanations
│   ├── amount_analyzer.py          # Price change & variability detection
│   ├── confidence_scorer.py        # 0-100 rule-based heuristic scoring
│   └── expense_calculator.py       # Frequency normalization & expenditure summary
├── storage/
│   ├── __init__.py
│   └── repository.py               # Abstract repository + LocalJSONRepository (Postgres-ready)
└── tests/
    ├── __init__.py
    ├── test_transaction_processor.py
    ├── test_merchant_normalizer.py
    ├── test_subscription_detector.py
    ├── test_amount_analyzer.py
    ├── test_expense_calculator.py
    └── test_api.py
```

---

## Setup & Installation

### 1. Create and activate a virtual environment

**Windows (PowerShell):**
```powershell
cd smart-subscription-detection
python -m venv venv
.\venv\Scripts\Activate.ps1
```

**macOS / Linux:**
```bash
cd smart-subscription-detection
python3 -m venv venv
source venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Run the FastAPI server

```bash
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Interactive Swagger documentation is available at:
- **Swagger UI:** http://127.0.0.1:8000/docs
- **ReDoc:** http://127.0.0.1:8000/redoc

### 4. Run the test suite

```bash
pytest -v
```

---

## REST API Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Health check, version, persistence mode, and endpoint list |
| `POST` | `/transactions/upload` | Upload & process CSV (`file` + `consent=true` form field) |
| `GET` | `/transactions` | List processed transactions with filters (`transaction_type`, `merchant`, `include_duplicates`, `include_refunds`, `include_invalid`, `limit`, `offset`) |
| `POST` | `/subscriptions/detect` | Run recurring detection & expense summary (optional JSON threshold overrides) |
| `GET` | `/subscriptions` | Retrieve detected candidates (`classification`, `frequency`, `price_status`, `include_non_recurring`, `min_confidence`) |
| `GET` | `/subscriptions/summary` | Retrieve monthly/annual estimates, actual historical spend, merchant breakdown, monthly timeline, cost changes, and assumptions |
| `GET` | `/subscriptions/{merchant}` | Detailed analysis for a merchant (case-insensitive, alias-aware e.g. `/subscriptions/netflix.com`) |

### Example Workflow (`curl`)

#### 1. Upload Sample CSV
```bash
curl -X POST "http://127.0.0.1:8000/transactions/upload" \
  -F "file=@data/sample_transactions.csv" \
  -F "consent=true"
```

#### 2. Execute Subscription Detection
```bash
curl -X POST "http://127.0.0.1:8000/subscriptions/detect" \
  -H "Content-Type: application/json" \
  -d "{}"
```

Optional threshold overrides:
```json
{
  "similarity_threshold": 82.0,
  "alias_threshold": 85.0,
  "min_interval_consistency_ratio": 0.75
}
```

#### 3. Query Specific Merchant (e.g. Netflix)
```bash
curl "http://127.0.0.1:8000/subscriptions/netflix"
```

Example response excerpt:
```json
{
  "queried_merchant": "netflix",
  "resolved_merchant": "NETFLIX",
  "subscription": {
    "merchant": "NETFLIX",
    "category": "Streaming",
    "currency": "INR",
    "transaction_count": 3,
    "frequency": "monthly",
    "classification": "strong_recurring_candidate",
    "amount_analysis": {
      "first_amount": 199.0,
      "previous_amount": 199.0,
      "latest_amount": 299.0,
      "absolute_difference": 100.0,
      "percentage_change": 50.25,
      "price_status": "price_increased",
      "has_price_change": true
    },
    "confidence": {
      "scoring_method": "rule_based_heuristic"
    }
  },
  "excluded_related_transactions": [
    { "exclusion_reason": "exact_duplicate" },
    { "exclusion_reason": "refund_credit" }
  ]
}
```

#### 4. Retrieve Expense Summary
```bash
curl "http://127.0.0.1:8000/subscriptions/summary"
```

---

## Integration Guide (For Other Hackathon Modules)

All core engines inside `services/` are completely independent of FastAPI and can be imported directly or consumed over HTTP:

- **HTTP Integration:** Deploy this service on an internal port (e.g. `8000`) and call `/transactions/upload` → `/subscriptions/detect` → `/subscriptions`, `/subscriptions/summary`, or `/subscriptions/{merchant}`.
- **Python Direct Import:**
  ```python
  from services.merchant_normalizer import MerchantNormalizer
  from services.transaction_processor import TransactionProcessor
  from services.subscription_detector import SubscriptionDetector

  processor = TransactionProcessor(merchant_normalizer=MerchantNormalizer())
  processed = processor.process_csv_bytes(csv_bytes, filename="statement.csv")
  candidates, summary = SubscriptionDetector().detect(processed.transactions)
  ```
- **Future PostgreSQL Integration:** Implement a `PostgresTransactionRepository` subclassing `storage.repository.TransactionRepository` and override FastAPI's `get_repository` dependency in `main.py` — no route or detection service changes required.

---

## Configuration (Environment Variables)

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `MAX_UPLOAD_SIZE_BYTES` | `5242880` (5 MB) | Max CSV upload size |
| `REQUIRE_EXPLICIT_CONSENT` | `true` | Require `consent=true` on upload |
| `DEFAULT_CURRENCY` | `INR` | Fallback currency when column omitted |
| `MERCHANT_ALIAS_THRESHOLD` | `85.0` | RapidFuzz threshold for known brand aliases |
| `MERCHANT_SIMILARITY_THRESHOLD` | `82.0` | RapidFuzz threshold for clustering unknown merchants |
| `MIN_INTERVAL_CONSISTENCY_RATIO` | `0.75` | Minimum fraction of intervals matching a cadence |
| `AMOUNT_STABLE_TOLERANCE_PCT` | `2.0` | Percentage range treated as stable pricing |
| `AMOUNT_VARIABLE_CV_THRESHOLD` | `0.15` | Coefficient of variation threshold for variable bills |
| `STORE_DIR` | `data/store` | Local JSON persistence directory |

---

## Security & Privacy Practices

- CSV-only upload restriction with extension, MIME, binary-byte, and size checks.
- Explicit user consent (`consent=true`) enforced on upload.
- Application logs emit aggregate counts only — never raw transaction descriptions, amounts, or references.
- Zero external API calls; bank passwords, OTPs, and UPI PINs are never requested or handled.
- Safe exception handler prevents leaking internal stack traces.

---

## Limitations

- This is a standalone hackathon MVP, **not** a certified Account Aggregator / banking integration.
- Uses local JSON persistence by default (`data/store/`); single-dataset storage is not multi-user/multi-tenant yet (swapping in PostgreSQL via `TransactionRepository` addresses this).
- Merchant alias catalog covers common Indian/global services; niche regional merchants are grouped conservatively as unknown merchants rather than categorized.
- Confidence scores are rule-based heuristics (0–100), not statistically calibrated probabilities trained on labeled bank datasets.
- Subscriptions with fewer than 2 observed debits cannot be distinguished from one-time purchases.
- Annualized and monthly equivalents are forward-looking estimates based on `latest_amount` (or `average_amount` for variable bills) and do not predict future tariff changes or cancellations.
