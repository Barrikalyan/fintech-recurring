# Smart Fintech Agent — Complete Project Report

**Date:** December 20, 2026  
**Repository:** `fintech-recurring` (Branch: `module7-cost-optimization`)  
**Stack:** FastAPI · SQLAlchemy 2.0 · Alembic · Neon PostgreSQL · LangGraph · Google Gemini (`gemini-3.5-flash-lite`) · Tavily Search API · scikit-learn (`IsolationForest`) · React + Vite + Tailwind CSS

> For visual system flows, ER diagrams, UML class/state/sequence diagrams, see [ARCHITECTURE.md](ARCHITECTURE.md).

---

## 1. Executive Summary

The **Smart Fintech Agent** is a full-stack, multi-user financial intelligence platform designed for Indian bank/card statements. It lets users securely upload CSV/XLSX statements, normalizes merchants, deduplicates overlapping slips, automatically detects recurring subscriptions, forecasts upcoming payments, flags price hikes and ML anomalies, sends due-date reminders, optimizes subscription costs, and coordinates all specialized agents behind one **Multi-Agent AI Investigator**.

A core engineering principle runs through the entire system:
> **Deterministic Python does all financial math (`Decimal`) and security checks; LangGraph + Gemini AI agents only reason over verified, user-scoped JSON evidence.**

---

## 2. Complete Feature Breakdown & How Each Works

### 2.1 User Management, Auth & Audit Logging
- **Registration & Login:** Argon2 password hashing (`argon2-cffi`), automatic parameter rehashing, `EmailStr` validation, email lowercasing, and **timing-attack protection** (dummy Argon2 verification for unknown emails).
- **Tokens & Sessions:** Short-lived **HS256 JWT access tokens (`15 min`)** kept in browser memory only (never `localStorage`). Opaque **refresh tokens** (`secrets.token_urlsafe(48)`) stored in Neon **only as SHA-256 hashes** and delivered strictly as `httpOnly` cookies (`path=/auth`).
- **Refresh Rotation & Reuse Detection:** Uses `SELECT ... FOR UPDATE` inside a DB transaction. Replaying an already-revoked token immediately **revokes all active tokens for that user** and logs `TOKEN_REUSE_DETECTED`.
- **Rate Limiting & Secret Hardening:** In-memory per-process rate limits on `/auth/register`, `/auth/login`, `/auth/refresh`. App refuses to start if `JWT_SECRET` is missing or `< 32` characters.
- **Audit Logging:** `audit_logs` table tracks `REGISTER`, `LOGIN_SUCCESS`, `LOGIN_FAILED`, `LOGOUT`, `TOKEN_REFRESH`, `TOKEN_REUSE_DETECTED`, `STATEMENT_CONSENT`, `STATEMENT_UPLOAD`, `TRANSACTION_DELETE`, and `UPLOAD_DELETE` — without logging passwords, tokens, attempted emails, or raw bank narrations.
- **Files:** `backend/app/services/auth_service.py`, `backend/app/services/audit_service.py`, `backend/app/api/deps.py`, `backend/app/models/audit_log.py`.

### 2.2 Bank Statement Upload, Parsing & Multi-Slip Deduplication
- **Consent & File Safety:** Requires `consent=true` (audited as `STATEMENT_CONSENT`). Accepts `.csv` and `.xlsx` only (rejects `.xlsm` and corrupt ZIPs), validates content rather than client MIME type, streams uploads with `MAX_UPLOAD_MB` (`413`), and stores files privately under `<UPLOAD_DIR>/<user_id>/<uuid>.<ext>`.
- **Smart Parsing:** Scans the first 30 rows to skip bank preambles, maps header aliases (`narration`, `particulars`, `remarks`, `withdrawal`/`deposit`, signed amounts, etc.), parses day-first Indian dates (`DD-MM-YYYY`), and reads all amounts strictly as **`Decimal`**.
- **Merchant Normalization (`normalize_merchant`):** Cleans payment-rail prefixes/noise (`UPI/DR`, `NACH`, `ACH D-`, `HDFC`, `@ybl`, `*MUM`, masked card numbers), matches `merchant_aliases.json`, and falls back to `rapidfuzz` (`>= 90`). Example: both `NETFLIX.COM*MUM` and `UPI/DR/716897684697/NETFLIX COM/HDFC/netflix@ybl` normalize to **`Netflix`**.
- **Atomic Deduplication:**
  - Exact same file → blocked by file **SHA-256** (`200`, `duplicate_file: true`).
  - Overlapping slips → deduplicated via PostgreSQL `INSERT ... ON CONFLICT (user_id, fingerprint) DO NOTHING` (`reference_id + date` when present; occurrence index when absent so two genuine identical same-day card charges are both kept).
- **Single-Slip vs. Combined Scope:** Every analytics, subscription, prediction, anomaly, mandate, optimization, and investigator endpoint supports optional `upload_id` to inspect one slip or all combined slips chronologically.
- **Files:** `backend/app/services/statement_parser.py`, `backend/app/services/transaction_service.py`, `backend/app/utils/merchant.py`.

### 2.3 Recurring Subscription Detection (Module 3)
- Groups user debits by normalized merchant and detects billing cadence (`weekly`, `biweekly`, `monthly`, `yearly`), typical/latest amount, confidence, and category (rule-based predefined categories via merchant normalizer).
- Rescues per-upload recurring streams when combining overlapping slips so cadence isn't lost.
- **Files:** `backend/app/services/subscription_service.py`, `frontend/src/pages/Subscriptions.jsx`.

### 2.4 Upcoming Payment Predictions (AI Agent)
- **Deterministic Forecasting (`prediction_service.py`):** Calendar-aware next due dates, 7-day / 30-day totals, projected monthly & yearly outflow, and potentially delayed renewals.
- **AI Narrative (`prediction_agent.py`):** Uses LangGraph `ToolNode` + Gemini with 3 `@tool` functions to produce concise commitments summaries with deterministic fallback.
- **Files:** `backend/app/services/prediction_service.py`, `backend/app/services/prediction_agent.py`, `frontend/src/pages/UpcomingPayments.jsx`.

### 2.5 Notification Center (In-App + SMTP Email)
- Per-user reminder preferences (`3 days before`, `1 day before`, `on due date`, timezone `Asia/Kolkata`).
- In-app notifications and verified live SMTP email dispatch logged in `notification_logs`. (SMS/WhatsApp fields removed from the active UI.)
- **Files:** `backend/app/services/notification_service.py`, `backend/app/models/notification.py`, `frontend/src/pages/Notifications.jsx`.

### 2.6 Price Increase, ML Anomaly Detection, Reports & Tavily Agent
- **Detectors (`anomaly_service.py`):** Wraps `module3/` detectors for **recurring price increases**, **Isolation Forest ML outliers** (`scikit-learn`), and **possible duplicate payments**.
- **Report Exports:**
  - `GET /anomalies/reports/export?format=csv` — formula-injection-safe CSV (`_csv_safe` neutralizes `= + - @ \t \r`).
  - `GET /anomalies/reports/export?format=pdf` — formatted executive PDF report (`fpdf2`).
- **AI Investigation Drawer (`POST /anomalies/investigate`):** LangGraph `ToolNode` inspects user's historical charges (`min`/`median`/`max`/`count`) and queries **Tavily** strictly using an **allowlisted public provider list** (`_SAFE_PUBLIC_PROVIDERS` — never sends raw narrations, amounts, or PII).
- **Files:** `backend/app/services/anomaly_service.py`, `backend/app/services/anomaly_agent.py`, `backend/app/api/routes/anomalies.py`, `frontend/src/pages/AnomalyDetection.jsx`.

### 2.7 Subscription Usage & Cost Optimization (Module 7 — AI Agent 3)
- **Deterministic Engine (`optimization_engine.py`):** Detects **same-category overlaps** (e.g., Streaming, Cloud Storage) and **cross-category bundle overlaps** (e.g., YouTube Premium + Spotify, Microsoft 365 + Google One/Dropbox/iCloud), computes exact `Decimal` monthly/yearly savings without double-counting, respects optional `target_monthly_budget`, `goal` (`balanced`/`aggressive`/`conservative`), and per-merchant `usage_level`/`priority`/`keep` pins.
- **Honest Usage Signal:** Without real app-usage telemetry, unverified items are labeled **"potentially unused"**, never definitively unused.
- **AI Agent (`optimization_agent.py`):** LangGraph `ToolNode` with 3 `@tool` functions + Gemini structured recommendations + deterministic fallback.
- **Files:** `backend/app/services/optimization_engine.py`, `backend/app/services/optimization_agent.py`, `backend/app/models/optimization.py`, `frontend/src/pages/CostOptimization.jsx`.

### 2.8 Basic Mandate Monitoring (Option A — Rail Signals)
- Reads raw `transactions.description` for explicit rail hints (`E-MANDATE`, `AUTOPAY`, `NACH`, `ACH`, `ECS`, `STANDING INSTRUCTION`, `UPI/DR`, `CARD / MERCHANT`, `IMPS`/`NEFT`/`RTGS`).
- Explicitly reports `autopay_confirmed: False`, `mandate_registry_connected: False`, and `limit_check_available: False` so the platform never fabricates mandate limits or expiry dates absent from standard bank statements.
- **Files:** `backend/app/services/mandate_service.py`, `backend/app/api/routes/mandates.py`.

### 2.9 Multi-Agent Investigation & Orchestration (Module 9)
- **Interactive Investigation (`POST /orchestrator/investigate`):** Coordinates all 5 specialized LangGraph nodes sequentially over shared `OrchestratorState` (1 Neon read pass, deterministic fan-out, 1 Gemini structured synthesis call), returning `answer`, `evidence_points`, `recommended_action`, `matched_transactions`, `sources`, `total_duration_ms`, and a 5-step **`agent_trace`**.
- **Supports Frequency & Charge Queries:** Includes regex query parsing (`₹` amounts, merchant hints, intents) and exact `frequency_counts` + per-frequency lists (`weekly`, `biweekly`, `monthly`, `yearly`).
- **Cross-Agent Executive Insights (`GET /orchestrator/insights`):** Auto-loads on `/investigator` combining Subscriptions, Predictions, Anomalies, Cost Optimization, and Mandate Signals into KPI cards, severity-coded insight cards, priority actions, and an INR-formatted executive summary.
- **Files:** `backend/app/services/orchestrator_agent.py`, `backend/app/api/routes/orchestrator.py`, `frontend/src/pages/Investigator.jsx`.

---

## 3. Summary of All AI Agents & Tools

All AI agents are **on-demand** (triggered by HTTP requests, no background cron). Each enforces a **`20s` LLM timeout (`max_retries=1`)**, **`12s` Tavily timeout**, **`60s` frontend Axios timeout**, and graceful **deterministic fallback**.

| Agent | Trigger Endpoint | Tools / Nodes | External APIs |
| :--- | :--- | :--- | :--- |
| **Cost Optimization Agent (Module 7)** | `POST /optimization/analyze` | `get_budget_and_savings_summary`, `get_subscription_overlaps`, `get_unused_candidates` | Gemini (`gemini-3.5-flash-lite`) |
| **Upcoming Predictions Agent** | `POST /predictions/generate` | `get_forecast_summary`, `get_upcoming_renewals`, `check_delayed_payments` | Gemini (`gemini-3.5-flash-lite`) |
| **Anomaly Investigation Agent** | `POST /anomalies/investigate` | `check_historical_merchant_charges`, `search_official_pricing` | Gemini + Tavily (allowlisted) |
| **Multi-Agent Orchestrator (Module 9)** | `POST /orchestrator/investigate`<br>`GET /orchestrator/insights` | 5 LangGraph nodes: Transaction Analysis, Subscription Detection, Anomaly Investigation, Mandate Monitoring, Financial Reporting | Gemini + optional Tavily |

> **Why single-round `ToolNode` (`rounds < 1`)?** Controls latency/cost and avoids Gemini 3.x `thought_signature` `400` errors on multi-turn `AIMessage.tool_calls` replays in `langchain-google-genai` 2.x.

---

## 4. Database Schema (Neon PostgreSQL)

9 SQLAlchemy 2.0 tables managed via Alembic migrations:
1. `users` — accounts, lowercased unique email, Argon2 `password_hash`, `is_active`.
2. `refresh_tokens` — SHA-256 `token_hash`, `expires_at`, `revoked_at`, self-referencing `replaced_by`.
3. `audit_logs` — security/lifecycle events (`JSONB details`, no secrets/PII).
4. `transaction_uploads` — statement metadata, `file_sha256`, UUID `storage_key`, row counts, `status`.
5. `transactions` — normalized `merchant_name`, `Decimal` `amount`, `DEBIT`/`CREDIT`, unique `(user_id, fingerprint)`.
6. `optimization_settings` — optional `target_monthly_budget`, `goal`.
7. `subscription_preferences` — per-merchant `usage_level`, `priority`, `keep`.
8. `notification_preferences` — reminder timing, channels, timezone.
9. `notification_logs` — dispatched in-app / email reminders and delivery status.

---

## 5. Key API Endpoints

| Prefix | Endpoints |
| :--- | :--- |
| `/auth` | `POST /register`, `POST /login`, `POST /refresh`, `POST /logout`, `GET /me` |
| `/transactions` | `POST /upload`, `GET /`, `GET /summary`, `GET /{id}`, `DELETE /{id}`, `GET /uploads`, `DELETE /uploads/{upload_id}` |
| `/subscriptions` | `GET /subscriptions` |
| `/predictions` | `GET /predictions`, `POST /predictions/generate` |
| `/notifications` | Preferences, list logs, mark read, send test email |
| `/anomalies` | `GET /anomalies`, `GET /anomalies/reports/export?format=csv\|pdf`, `POST /anomalies/investigate` |
| `/optimization` | `GET /optimization`, `POST /optimization/analyze`, `GET/PUT /optimization/preferences` |
| `/mandates` | `GET /mandates/signals`, `GET /mandates/signals/merchant` |
| `/orchestrator` | `GET /orchestrator/insights`, `POST /orchestrator/investigate` |

All non-auth routes require `Authorization: Bearer <access_token>` and isolate data strictly to `current_user.id` (returning `404` for cross-user IDs).

---

## 6. Security Controls Summary

- Argon2 hashing + dummy-hash timing defense on login.
- JWT access token in memory (`15m`, pinned `HS256`, `type="access"` check) + `httpOnly` refresh cookie + rotation & reuse detection.
- Strict `user_id` isolation on every query, service, AI tool, and file upload directory.
- Upload consent logging, extension + content validation, streaming size cap, UUID storage paths, SHA-256 + fingerprint deduplication.
- Formula-injection-safe CSV exports (`_csv_safe`).
- Tavily public-provider allowlist (`_SAFE_PUBLIC_PROVIDERS`) — zero PII sent externally.
- Explicit CORS allowlist (`allow_credentials=True`, never `*`).

---

## 7. Frontend Pages

- `/login`, `/register` — Authentication
- `/` — Financial Overview (KPIs & charts)
- `/transactions` — Filterable, paginated ledger (single-slip or combined)
- `/upload` — CSV/XLSX upload with consent & rejection report
- `/subscriptions` — Detected recurring subscriptions & categories
- `/upcoming` — Upcoming Payments & AI forecast generator
- `/anomalies` — Anomaly Detection, CSV/PDF export buttons & **Investigate with AI (Tavily)** drawer
- `/optimization` — Cost Optimization Agent (budget, preferences, pins, overlaps, `tools_used`)
- `/investigator` — **Module 9 Multi-Agent Investigator** (answer card, 5-agent trace, Cross-Agent Executive Insights)
- `/notifications` — Notification Center (In-App + SMTP Email)
- `/alerts` — Payment Alerts & price step-ups
- `/settings` — Account settings

---

## 8. Verified Checks & Current Limitations

### Verified Results
- `backend/tests/test_anomalies_api.py` — **`4 passed in 23.07s`** (price hikes, outliers, CSV/PDF export, mocked Tavily investigation)
- `backend/tests/test_mandate_service.py` — **`2 passed in 10.30s`** (rail patterns, auth, signals, user isolation)
- `backend/tests/test_orchestrator_api.py` — **`2 passed in 16.77s`** (5-agent trace, ₹999 query, insights endpoint, user isolation)
- Live smoke check of `run_anomaly_investigation` — verified `analysis_source: gemini_langgraph`, both `@tool` calls, and `3` live Tavily sources on `user3@gmail.com`.
- Live SMTP email delivery — verified `test_email_status: sent`.
- Frontend production build (`npm run build`) — **`✓ built in 19.92s`**.

### Honest Limitations & Future Roadmap
1. **No live bank / NPCI / Account Aggregator mandate registry:** mandate limits and expiry dates cannot be verified from CSV statements alone.
2. **Predefined rule-based categorization:** consistent and fast today; future enhancement is LLM fallback strictly for `"Unknown"` merchants cached in PostgreSQL.
3. **In-memory auth rate limiting:** per-process only; move to Redis for multi-instance production deployments.
4. **No persisted AI run history / audit log UI:** `agent_trace` and timings are returned per request; persisting them for analytics is a clean future addition.
