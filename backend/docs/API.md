# Smart Fintech Agent — Backend API Reference

All endpoints except `/health` and `/auth/{register,login,refresh,logout}` require a valid `Authorization: Bearer <access_token>` header (`Depends(get_current_user)`).

## Standard Error Format

All errors use:

```json
{
  "detail": "Human-readable error explanation.",
  "code": "MACHINE_READABLE_CODE"
}
```

---

## Statement Upload & Parsing Rules

### Upload Endpoint: `POST /transactions/upload`

- **Auth**: `Authorization: Bearer <access_token>`
- **Content-Type**: `multipart/form-data`
- **Fields**:
  - `file`: `.csv` or `.xlsx` (max `MAX_UPLOAD_MB`, default `5` MB; max `MAX_UPLOAD_ROWS`, default `20000`)
  - `consent`: boolean form field (`true` required; missing or `false` returns `400` `CONSENT_REQUIRED` and logs `STATEMENT_CONSENT`)
- **File safety**:
  - Validates `.csv` (valid UTF-8/Latin-1 text, no NUL bytes) and `.xlsx` (valid ZIP archive, first sheet read-only via `openpyxl`; `.xlsm` rejected).
  - Streams upload in 64 KB chunks and aborts with `413` `FILE_TOO_LARGE` once `MAX_UPLOAD_MB` is exceeded.
  - Stored under `UPLOAD_DIR/<user_id>/<random_uuid>.<ext>` (client filename is sanitized and never used in filesystem paths).
  - Duplicate exact-file upload (`sha256` match for same `user_id`) returns `200 OK` with `duplicate_file: true` and deletes the temporary copy.

**Response (`201 Created`)**:
```json
{
  "upload_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "COMPLETED",
  "original_filename": "demo_statement.csv",
  "duplicate_file": false,
  "total_rows": 182,
  "imported_rows": 180,
  "duplicate_rows": 0,
  "rejected_rows": 2,
  "rejected_details": [
    { "row": 181, "code": "INVALID_DATE", "reason": "Date format is invalid (expected YYYY-MM-DD or DD-MM-YYYY)." },
    { "row": 182, "code": "ZERO_AMOUNT", "reason": "Transaction amount is invalid or zero." }
  ],
  "date_from": "2026-07-01",
  "date_to": "2026-12-19"
}
```

### Parsing Rules & Rejection Codes

- **Header detection**: Scans first 30 rows case-insensitively (ignoring spaces/underscores/punctuation). Preamble rows above header are ignored. Any `merchant_name` column in the file is ignored; `merchant_name` is always derived via `normalize_merchant(description)`.
- **Dates**: Accepts `YYYY-MM-DD` first, then explicit **day-first (India)** formats (`%d-%m-%Y`, `%d/%m/%Y`, `%d %b %Y`, `%d-%b-%Y`). Ambiguous dates like `05/06/2026` are always interpreted as `5 June 2026`. Dates before `2000-01-01` or more than 1 day in the future are rejected.
- **Amounts**: Stored as positive `NUMERIC(15,2)` `Decimal` (no floats). Strips `₹`, `Rs`, `INR`, commas, spaces.
- **Blank & footer rows**: Blank rows and footer/total rows without a valid date are skipped silently.
- **Row rejection codes**: `UNSUPPORTED_CURRENCY`, `MISSING_DATE`, `INVALID_DATE`, `DATE_OUT_OF_RANGE`, `MISSING_DESCRIPTION`, `INVALID_AMOUNT`, `ZERO_AMOUNT`, `INVALID_PRECISION`, `NEGATIVE_AMOUNT`, `BOTH_DEBIT_AND_CREDIT`, `MISSING_AMOUNT`, `MISSING_TYPE`, `INVALID_TYPE`, `CONFLICTING_SIGN_AND_TYPE`.

### Fingerprint Deduplication & Delete Caveat

- When `reference_id` is present, the SHA-256 fingerprint hashes `user_id | date | REF | reference_id` so the same transaction ID on the same date is always deduplicated across different slips even if description text varies slightly. When `reference_id` is absent, it hashes `user_id | date | normalized_description | amount_2dp | type | occurrence_index` (`1, 2, ...`).
- Re-uploading overlapping statements skips existing rows via `ON CONFLICT (user_id, fingerprint) DO NOTHING`.
- **Important**: Hard-deleting a transaction via `DELETE /transactions/{id}` removes its fingerprint from `transactions`; re-uploading the same statement (or an overlapping statement with that row) can re-import a deleted transaction unless the entire upload is also replaced.

---

## Transaction & Upload Endpoints

### `GET /transactions`
Query params: `limit` (default `50`, max `200`), `offset` (`0`), `start_date`, `end_date`, `transaction_type` (`DEBIT`|`CREDIT`), `merchant` (exact normalized name), `q` (case-insensitive description search, LIKE wildcards escaped), `upload_id` (filter to one slip or omit for all slips combined), `sort_by` (`date`|`amount`, default `date`), `sort_order` (`asc`|`desc`, default `desc`).

```json
{
  "items": [
    {
      "id": "UUID",
      "user_id": "UUID",
      "upload_id": "UUID",
      "transaction_date": "2026-12-05",
      "description": "NETFLIX.COM*MUM",
      "merchant_name": "Netflix",
      "amount": "299.00",
      "transaction_type": "DEBIT"
    }
  ],
  "total": 180,
  "limit": 50,
  "offset": 0
}
```

### `GET /transactions/summary`
Optional query params: `start_date`, `end_date`, `upload_id` (filter totals and charts to a single statement slip or omit for deduplicated combined totals). Exact SQL `Decimal` aggregates serialized as strings:

```json
{
  "total_transactions": 180,
  "total_debit": "142310.50",
  "total_credit": "510000.00",
  "net": "367689.50",
  "date_from": "2026-07-01",
  "date_to": "2026-12-19",
  "by_month": [
    { "month": "2026-12", "debit": "24500.00", "credit": "85000.00", "count": 30 }
  ],
  "top_merchants": [
    { "merchant": "LIC", "total_debit": "12000.00", "count": 1 }
  ]
}
```

### `GET /transactions/{id}` & `DELETE /transactions/{id}`
- Both return `404` (`TRANSACTION_NOT_FOUND`) if missing or owned by another user.
- `DELETE` returns `204 No Content` and logs `TRANSACTION_DELETE` in `audit_logs`.

### `GET /transactions/uploads` & `DELETE /transactions/uploads/{upload_id}`
- `GET /transactions/uploads` returns the user's uploads newest first.
- `DELETE /transactions/uploads/{upload_id}` cascades to `transactions`, deletes the stored file, writes `UPLOAD_DELETE` audit log, and returns `204 No Content` (`404` if missing or another user's).

---

## Security Notes (CSV Formula Injection & XSS)

- Transaction descriptions are stored verbatim and **may begin with `=`, `+`, `-`, or `@`**.
- **Frontend**: Render `description` strictly as plain text (never `dangerouslySetInnerHTML`).
- **Future CSV Exports**: Neutralize formula injection (e.g., prefix leading `=`, `+`, `-`, `@`, `\t`, `\r` with `'`) before writing cells to exported CSV/XLSX files.

---

## Guide for Teammates

- Import `normalize_merchant` from `app.utils.merchant` (`normalize_merchant(description: str) -> str | None`) when normalizing or matching merchant labels in subscription/anomaly modules.
- Always read transaction data through `app.services.transaction_service` (`get_user_transactions`, `get_transaction_for_user`, `get_user_transaction_summary`) rather than querying ORM tables directly.

---

## Module 7 — Cost Optimization & Usage Agent Endpoints (`/optimization/*`)

- `GET /optimization/preferences` & `PUT /optimization/preferences` — Optional user target monthly budget (`target_monthly_budget`), optimization `goal` (`balanced` | `aggressive` | `conservative`), and per-merchant `usage_level` (`frequent` | `occasional` | `rarely` | `unused` | `unknown`), `priority` (`essential` | `nice_to_have` | `low_priority`), and `keep` pin.
- `POST /optimization/analyze` & `GET /optimization` — Runs deterministic overlap/unused savings calculation + LangGraph Google Gemini reasoning (with deterministic offline fallback). Without explicit usage data, candidates are strictly labeled `potentially_unused`.
