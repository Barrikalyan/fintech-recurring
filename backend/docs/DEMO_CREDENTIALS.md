# Demo User & Seed Data Reference

## Demo User Account

| Field | Value |
| --- | --- |
| Name | `Demo Fintech User` |
| Email | `demo@smartfintech.local` |
| Active | `true` |
| Password | Configured via `DEMO_USER_PASSWORD` in `.env` (stored as an Argon2id hash by `seed_demo_data.py`) |

## Seeded Dataset Overview

Running `python -m scripts.seed_demo_data` (from `backend/`, with `ENV=dev` and `DEMO_USER_PASSWORD` set) creates ~6 months (`2026-07` through `2026-12`) of synthetic statement rows for the demo user:

- **Monthly salary credits**: 6 `CREDIT` entries (`85000.00` on the 1st of each month)
- **8 recurring subscriptions** (with realistic monthly description variations):
  - `Netflix` (`199.00` in Jul–Sep -> **price increase** to `299.00` in Oct–Dec)
  - `Spotify` (`119.00`)
  - `YouTube Premium` (`149.00`)
  - `Apple iCloud+` (`75.00`)
  - `Amazon Prime` (`299.00`)
  - `Cult.fit` (`1499.00`)
  - `Airtel Fiber` (`999.00`)
  - `OpenAI ChatGPT` (`1650.00`)
- **Overlapping duplicate-style service**: `Google One` (`130.00` monthly cloud storage alongside `Apple iCloud+`)
- **Annual payment**: `Amazon Prime` annual plan (`1499.00` on `2026-09-10`)
- **Normal non-recurring spending**: Zomato, Blinkit, Shell, plus two identical same-day `Blue Tokai` coffee transactions (`280.00` each on `2026-11-20`) to validate occurrence-index deduplication.

## Running the Seed Script

```powershell
# From E:\Fintech\fintech-recurring\backend
..\venv\Scripts\python.exe -m scripts.seed_demo_data
```

- Refuses to run unless `ENV=dev` and `DEMO_USER_PASSWORD` is non-empty.
- Idempotent: running it multiple times inserts `0` duplicate transactions and updates the demo user's Argon2 password hash.
