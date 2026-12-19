# Database Schema & Integration Contract

## Overview

- **Database**: PostgreSQL on Neon
- **Driver**: Psycopg 3 (`postgresql+psycopg://...` with `sslmode=require`)
- **ORM**: SQLAlchemy 2.0 (`Mapped` / `mapped_column`)
- **Migrations**: Alembic (`DATABASE_URL_DIRECT` non-pooled connection; single initial revision `0001_initial_schema`)
- **Primary Keys**: `UUID` across all tables (`default=uuid.uuid4`, `server_default=gen_random_uuid()`)
- **Timestamps**: `TIMESTAMPTZ` with `server_default=func.now()`

---

## Tables

### 1. `users`

| Column | Type | Nullable | Default / Constraint | Notes |
| --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `PK`, `gen_random_uuid()` | User identifier |
| `name` | `VARCHAR(100)` | NO | — | Display name |
| `email` | `VARCHAR(255)` | NO | Normalized lowercase | Stored lowercase via ORM validator |
| `password_hash` | `TEXT` | NO | — | Password hash (never logged/exposed) |
| `is_active` | `BOOLEAN` | NO | `true` | Account active flag |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | Account creation timestamp |

- **Indexes**:
  - `uq_users_email_lower`: `UNIQUE INDEX` on `lower(email)`

---

### 2. `transaction_uploads`

| Column | Type | Nullable | Default / Constraint | Notes |
| --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `PK`, `gen_random_uuid()` | Upload batch identifier |
| `user_id` | `UUID` | NO | `FK -> users.id ON DELETE CASCADE` | Owner user |
| `original_filename` | `VARCHAR(255)` | YES | — | Original client filename |
| `storage_key` | `VARCHAR(500)` | YES | — | Local/object storage path |
| `file_type` | `VARCHAR(20)` | YES | — | e.g. `csv`, `pdf`, `xlsx` |
| `file_sha256` | `VARCHAR(64)` | YES | — | SHA-256 hex of raw uploaded file |
| `status` | `VARCHAR(20)` | NO | `'PENDING'`, `CHECK IN ('PENDING','PROCESSING','COMPLETED','FAILED')` | Ingestion state |
| `total_rows` | `INT` | NO | `0` | Parsed rows count |
| `imported_rows` | `INT` | NO | `0` | Inserted rows count |
| `duplicate_rows` | `INT` | NO | `0` | Skipped duplicate rows count |
| `rejected_rows` | `INT` | NO | `0` | Rejected rows count |
| `error_message` | `TEXT` | YES | — | Failure details if `FAILED` |
| `uploaded_at` | `TIMESTAMPTZ` | NO | `now()` | Upload timestamp |

- **Indexes**:
  - `ix_transaction_uploads_user_id` on `(user_id)`
  - `uq_transaction_uploads_user_file_sha256`: partial `UNIQUE INDEX` on `(user_id, file_sha256) WHERE file_sha256 IS NOT NULL` (prevents duplicate re-uploads of the exact same file by the same user)

---

### 3. `transactions`

| Column | Type | Nullable | Default / Constraint | Notes |
| --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `PK`, `gen_random_uuid()` | Transaction identifier |
| `user_id` | `UUID` | NO | `FK -> users.id ON DELETE CASCADE` | Owner user |
| `upload_id` | `UUID` | NO | `FK -> transaction_uploads.id ON DELETE CASCADE` | Source upload batch |
| `transaction_date` | `DATE` | NO | — | Statement posting/transaction date |
| `description` | `TEXT` | NO | — | Original raw statement description (never modified) |
| `merchant_name` | `VARCHAR(255)` | YES | — | Normalized merchant name (filled by upload pipeline) |
| `amount` | `NUMERIC(15,2)` | NO | `CHECK (amount > 0)` | Always strictly positive `Decimal` |
| `transaction_type` | `VARCHAR(10)` | NO | `CHECK (transaction_type IN ('DEBIT','CREDIT'))` | Cash-flow direction |
| `reference_id` | `VARCHAR(100)` | YES | — | Bank reference / UTR if present |
| `fingerprint` | `VARCHAR(64)` | NO | — | SHA-256 hex deduplication key |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | Row insertion timestamp |

- **Constraints & Indexes**:
  - `uq_transactions_user_fingerprint`: `UNIQUE (user_id, fingerprint)`
  - `ck_transactions_amount_positive`: `CHECK (amount > 0)`
  - `ck_transactions_transaction_type_valid`: `CHECK (transaction_type IN ('DEBIT','CREDIT'))`
  - `ix_transactions_user_date` on `(user_id, transaction_date)`
  - `ix_transactions_user_merchant` on `(user_id, merchant_name)`
  - `ix_transactions_upload_id` on `(upload_id)`

---

### 4. `refresh_tokens`

| Column | Type | Nullable | Default / Constraint | Notes |
| --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `PK`, `gen_random_uuid()` | Token record ID |
| `user_id` | `UUID` | NO | `FK -> users.id ON DELETE CASCADE` | Owner user |
| `token_hash` | `VARCHAR(255)` | NO | `UNIQUE` | SHA-256 hex of refresh token (raw token never stored) |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | Issuance time |
| `expires_at` | `TIMESTAMPTZ` | NO | — | Expiration time |
| `revoked_at` | `TIMESTAMPTZ` | YES | — | Revocation time if rotated/logged out |
| `replaced_by` | `UUID` | YES | `FK -> refresh_tokens.id ON DELETE SET NULL` | Self-FK for rotation / reuse detection |

- **Indexes**:
  - `ix_refresh_tokens_user_id` on `(user_id)`
  - `uq_refresh_tokens_token_hash` on `(token_hash)`

### 5. `audit_logs`

| Column | Type | Nullable | Default / Constraint | Notes |
| --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `PK`, `gen_random_uuid()` | Audit entry ID |
| `user_id` | `UUID` | YES | `FK -> users.id ON DELETE SET NULL` | Nullable user reference |
| `action` | `VARCHAR(50)` | NO | — | e.g. `REGISTER`, `LOGIN_SUCCESS`, `LOGIN_FAILED`, `LOGOUT`, `TOKEN_REFRESH`, `TOKEN_REUSE_DETECTED` |
| `entity_type` | `VARCHAR(50)` | YES | — | Target entity (`user`, `refresh_token`, etc.) |
| `entity_id` | `VARCHAR(64)` | YES | — | Target entity identifier |
| `ip_address` | `VARCHAR(45)` | YES | — | Client IP (IPv4/IPv6) |
| `details` | `JSONB` | YES | — | Non-sensitive event metadata (never passwords, tokens, emails, or descriptions) |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | Event timestamp |

- **Indexes**:
  - `ix_audit_logs_user_created` on `(user_id, created_at)`
  - `ix_audit_logs_action` on `(action)`

### 6. `optimization_settings` & 7. `subscription_preferences` (Module 7)

- **`optimization_settings`**: `id` (`UUID` PK), `user_id` (`UUID` UNIQUE FK `users.id ON DELETE CASCADE`), `target_monthly_budget` (`NUMERIC(15,2)` NULL, `CHECK >= 0`), `goal` (`VARCHAR(20)` `CHECK IN ('balanced','aggressive','conservative')`), `updated_at`.
- **`subscription_preferences`**: `id` (`UUID` PK), `user_id` (`UUID` FK `users.id ON DELETE CASCADE`, indexed), `merchant` (`VARCHAR(255)`), `usage_level` (`VARCHAR(20)` `CHECK IN ('frequent','occasional','rarely','unused','unknown')`), `priority` (`VARCHAR(20)` NULL `CHECK IN ('essential','nice_to_have','low_priority')`), `keep` (`BOOLEAN` default `false`), `updated_at`; `UNIQUE (user_id, merchant)`.

---

## Relationships & Cascades

- `User` **1 — N** `TransactionUpload` (`cascade="all, delete-orphan"`, DB `ON DELETE CASCADE`)
- `User` **1 — N** `Transaction` (`cascade="all, delete-orphan"`, DB `ON DELETE CASCADE`)
- `TransactionUpload` **1 — N** `Transaction` (`cascade="all, delete-orphan"`, DB `ON DELETE CASCADE`)
- `User` **1 — N** `RefreshToken` (`cascade="all, delete-orphan"`, DB `ON DELETE CASCADE`)
- `RefreshToken` **N — 1** `RefreshToken` (`replaced_by -> refresh_tokens.id`, DB `ON DELETE SET NULL`)

---

## Financial & Deduplication Rules

### Amount-Sign Rule
- `transactions.amount` is **`NUMERIC(15, 2)`** and **ALWAYS strictly positive (`> 0`)**.
- Cash-flow direction is represented exclusively by `transaction_type` (`'DEBIT'` or `'CREDIT'`).
- Use Python `decimal.Decimal` everywhere in financial code. `float` values are rejected.

### Fingerprint Rule (`app/utils/fingerprint.py`)
`fingerprint` is the lowercase SHA-256 hex digest of:

- **When `reference_id` is present**:
  ```text
  user_id | transaction_date (ISO YYYY-MM-DD) | REF | reference_id (trimmed)
  ```
  Same user + same transaction ID (`reference_id`) + same date always deduplicates as one transaction across different statements even if narration formatting differs.
- **When `reference_id` is absent**:
  ```text
  user_id | transaction_date (ISO YYYY-MM-DD) | normalized_description | amount (2dp) | transaction_type | occurrence_index
  ```

Where:
- `normalized_description`: trimmed, internal whitespace collapsed to a single space, uppercased.
- `amount`: `Decimal` quantized to 2 decimal places (e.g. `199.00`).
- `occurrence_index`: 1-based index of identical `(date, normalized_description, amount, type)` rows within that single statement file, assigned via `assign_occurrence_indexes`.

**Behavior**:
- Re-importing the exact same statement generates identical fingerprints and skips duplicates (`0` new rows).
- Two legitimate identical transactions inside one statement receive `occurrence_index = 1` and `2`, so both are preserved.
- **Known limitation**: When a statement lacks `reference_id`, overlapping date-range statement exports can miscount `occurrence_index` on boundary days if the two files include different subsets of identical transactions on that boundary date.

---

## Teammate Read-Only Service & Integration Contract

Teammates building subscription detection, anomaly/price-increase detection, and payment prediction **must call the read-only service functions** in `app/services/transaction_service.py` rather than querying ORM tables directly:

```python
from app.services.transaction_service import (
    get_user_transactions,
    get_transaction_for_user,
)
```

- `get_user_transactions(db, user_id, start_date=None, end_date=None, transaction_type=None, merchant_name=None) -> list[Transaction]`
  - Returns the user's transactions ordered chronologically by `transaction_date`.
- `get_transaction_for_user(db, user_id, transaction_id) -> Transaction | None`
  - Filters by both `transaction_id` and `user_id` so another user's record is never exposed (callers should return HTTP `404` when `None`).

### Pydantic v2 Read Schema (`app/schemas/transaction.py` — `TransactionRead`)

`Decimal` `amount` is serialized as a **string** with two decimal places:

```json
{
  "id": "UUID",
  "user_id": "UUID",
  "upload_id": "UUID",
  "transaction_date": "2026-12-05",
  "description": "NETFLIX SUBSCRIPTION",
  "merchant_name": "Netflix",
  "amount": "199.00",
  "transaction_type": "DEBIT"
}
```
