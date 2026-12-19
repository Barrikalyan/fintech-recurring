# Module 3 Transaction Investigation Agent — Test Report

**Generated:** 2026-12-19 20:47 +05:30  
**Target:** `module3`  
**Scope:** Existing saved detections, investigation API, LangGraph routing, provider fallbacks, persistence, transaction immutability, and React alert UI.

## Summary

| Area | Result | Evidence |
|---|---|---|
| Startup | PASS | FastAPI `/health` returned healthy/database connected; frontend returned HTTP 200 |
| Backend suite | PASS | 34 passed, 13 deprecation warnings, exit code 0; destructive suite ran on isolated database copy |
| Live detection investigations | PASS | Four existing alerts returned HTTP 201 and reports were retrievable |
| Browser E2E | PASS | Real UI action called the running API and displayed an evidence-only price investigation |
| Gemini live call | NOT TESTED | `GEMINI_API_KEY` is not configured; deterministic mock/failure tests passed |
| Tavily live call | NOT TESTED | `TAVILY_API_KEY` is not configured; deterministic request/filter/failure tests passed |
| Live database integrity | PASS | SQLite integrity `ok`; exact eight transaction rows, four alerts, and three analysis runs unchanged |

Five investigation reports were added to the live database (four API exercises plus one browser exercise). No transaction, alert, analysis-run, or mandate record was modified or deleted. The project has no mandate table/model.

## Inspected Architecture

- API: `POST /api/agent/investigate`, `GET /api/agent/investigations/{investigation_id}`, existing transaction/alert/summary routes.
- Evidence models: `TransactionRecord`, `AlertRecord`, and `InvestigationRecord`; no subscription or mandate model exists.
- Workflow: LangGraph validates the persisted alert, conditionally routes to anomaly/duplicate/price investigation, compares evidence in Python, conditionally routes public pricing research, generates/validates a report, and persists the report with audit events.
- Gemini: `ChatGoogleGenerativeAI`, configured by `GEMINI_API_KEY` and `GEMINI_MODEL`; without a key, reports are marked `evidence_only`.
- Tavily: public-provider allowlist and public provider/country-only query; no request is sent when the API key is absent.

## Requested Test Cases

| Test | Input | Expected | Actual | Result |
|---|---|---|---|---|
| Price increase from uploaded CSV | Stored Netflix alert `ALT-0003`, transactions `T001` and `T004` | Retrieve the alert’s two source records; calculate change and describe unavailable mandate evidence honestly | HTTP 201; completed; INR 199 → 299, +100 / 50.25%, 31-day interval; both transaction IDs matched database rows; mandate unavailable; report retrieved by ID | PASS |
| Duplicate candidate from uploaded CSV | Stored Spotify alert `ALT-0002`, records `T005`, `T007`, `T008` | Compare distinct IDs, merchant, amount, currency and dates; do not claim a confirmed second debit | HTTP 201; completed; three distinct IDs, INR 119, within one day, `strong_duplicate_candidate`; explanation did not confirm a debit | PASS |
| Anomaly with no merchant history | Stored anomaly `ALT-0001`, `T006` (Unknown Merchant, INR 5,000) | Report insufficient evidence rather than inventing history | HTTP 201; `insufficient_evidence`; one database-backed record and no prior same-merchant history | PASS |
| Anomaly with historical merchant payment | Stored anomaly `ALT-0004`, `T004` (Netflix, INR 299) | Compare against actual prior Netflix payment | HTTP 201; completed; INR 299 vs prior median INR 199, ratio 1.503; evidence IDs were present in SQLite | PASS |
| LangGraph branch routing | All four stored alerts above | Route each type to its dedicated evidence node | Persisted audit events show `read_price_evidence`, `read_duplicate_evidence`, or `read_anomaly_evidence` matching the requested detection type | PASS |
| Investigation persistence | The four API investigation requests | Save each report and retrieve the same report by generated ID | All POSTs returned 201; each GET returned the saved report | PASS |
| Invalid detection ID | `ALT-DOES-NOT-EXIST`, type `anomaly` | HTTP 404, no fabricated alert | HTTP 404 | PASS |
| Detection type mismatch | Price alert `ALT-0003`, requested type `duplicate` | HTTP 422, original alert unchanged | HTTP 422; original alerts and transactions remained unchanged | PASS |
| Missing mandate data | Price/anomaly cases; no mandate model/table exists | State mandate details/limit are unavailable | Reports say unavailable; no limit was invented | PASS |
| Missing transaction history | Isolated anomaly/price fixtures with missing prior rows | Mark insufficient evidence and identify missing history | Mocked/in-memory tests returned `insufficient_evidence` and missing-history notes | PASS |
| Gemini-generated explanation using real data | Live API configuration | Gemini should use retrieved evidence and return a structured narrative | Not possible live: no Gemini key. Mock test verified structured output and that minimized transaction details are supplied only with explicit `GEMINI_SHARE_TRANSACTION_DATA=true`; default mode withholds IDs, merchant, date, and amount | PARTIAL |
| Gemini provider failure | Mocked provider timeout | Controlled, clearly marked fallback; no fabricated Gemini result | Test returned `evidence_only` and a Gemini-unavailable note | PASS |
| Tavily conditional routing | Existing price, duplicate, anomaly alerts | Search only for recognized price-increase providers | Audit has a pricing-search event only for price alerts; duplicate/anomaly routes have no such event. No live search ran because the Tavily key is absent | PASS |
| Tavily private-data protection | Mocked search request; arbitrary merchant and Netflix cases | Search only public provider/country terms; do not send transaction IDs, amounts, dates, or arbitrary merchant names | Mock verified query contains provider and country only; arbitrary merchant caused no search; unrelated results were discarded | PASS |
| Tavily API failure | Mocked Tavily timeout | Continue with internal evidence and report unavailability | Test completed with internal evidence and Tavily-unavailable note | PASS |
| No invented transaction/source/mandate details | Live database report evidence and provider-unavailable paths | Every transaction ID should exist; no unsupported mandate or pricing result | All returned evidence IDs matched stored transactions; mandate unavailable; no external sources returned; Gemini was not called live | PASS |
| Transaction/mandate immutability | Live before/after SQLite comparison | Do not modify/delete transactions or mandates | Exact expected eight transaction rows remained unchanged; alert count stayed 4, run count stayed 3; no mandate table/model exists | PASS |
| React dashboard interaction | Opened existing Netflix alert and clicked “Investigate with AI” | Real API request and visible result | Browser received real API response; displayed completed result, two evidence rows, INR 199→299 comparison and evidence-only notice | PASS |

## Automated Test Evidence

Command run against an isolated copy of the backend (so its existing destructive tests could not affect the live database):

```powershell
python -m pytest -q
```

Result: **34 passed, 13 warnings, exit code 0**.

The investigation tests cover price, duplicate, anomaly, missing history, missing mandate, cross-currency mismatch, Gemini missing/failure, Tavily missing/failure, unrelated search results, arbitrary merchant suppression, structured Gemini output, and API persistence/type validation.

Warnings are existing FastAPI/Starlette HTTP status constant and PDF-library deprecations; no test failed.

## Runtime and Environment

```yaml
environment:
  docker: UNAVAILABLE — Docker daemon not responding
  node: AVAILABLE — v22.17.0
  playwright: AVAILABLE — 1.66.1; browser interaction executed
  infra-tier: FALLBACK(embedded SQLite) — existing application database
  browser-tier: PRIMARY(Playwright) — real browser against the running app
startup: PASS — FastAPI health/database connected; React page HTTP 200
integration: PASS — exit_code: 0, passed: 34, failed: 0, skipped: 0; isolated SQLite suite and live API checks
e2e: PASS — real alert-to-investigation UI journey; provider calls unavailable due missing credentials
overall: NEEDS_SIGNOFF — application flow works; live Gemini/Tavily behavior and LLM factuality remain unverified
```

## Remaining Issues

1. Gemini and Tavily real provider calls were not executed because their API keys are not configured.
2. With the default privacy setting, Gemini receives only derived flags, not exact transaction evidence. Sending minimized amounts/dates/merchant context requires explicit `GEMINI_SHARE_TRANSACTION_DATA=true`. The actual Gemini explanation therefore was not verified as evidence-grounded.
3. Prompts and structured output do not mathematically guarantee that a live LLM never hallucinates. The report separates deterministic evidence/calculations from the generated narrative, but semantic fact-checking of a live response remains unverified.
4. Module 3 has no mandate or separate subscription data, so related details cannot be verified here.
5. Docker was unavailable; backend integration tests used SQLite, which is the application’s existing database. This project has no containerized database dependency.
