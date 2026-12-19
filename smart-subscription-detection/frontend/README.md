# RecurLens — Smart Subscription Detection Dashboard (Frontend)

Modern dark-navy fintech React dashboard for **Module 2: `smart-subscription-detection`**.

Built with **React + Vite**, **Tailwind CSS v4**, **Axios**, **Recharts**, and **Lucide React**. Every statistic, chart, table, and merchant breakdown is fetched live from the existing FastAPI backend — no hardcoded or fake subscription data is used.

---

## Features

- **Overview:** KPI cards (total transactions, recurring subscriptions, monthly equivalent, estimated annual expense), merchant-wise bar chart, payment frequency donut chart, detected price changes, and clickable merchant breakdown.
- **Upload Transactions:** Drag-and-drop CSV upload, browse button, explicit consent checkbox (`consent=true`), upload progress bar, processing summary, warnings, and rejected invalid rows report (`POST /transactions/upload`).
- **Transaction History:** Searchable, filterable table (`debit`/`credit`, `eligible`, `duplicates`, `refunds`, `unknown`), normalized vs original descriptions, reference IDs, and invalid row toggle (`GET /transactions`).
- **Subscription Detection:** Prominent **Detect Subscriptions** button (`POST /subscriptions/detect`), candidate list (`GET /subscriptions`) with search and filtering by classification, frequency, and price status, heuristic confidence meter, and clickable rows.
- **Subscription Details:** Slide-over analysis panel fetching `GET /subscriptions/{merchant}` with rule-based explanation, amount history area chart, 5-factor confidence breakdown, supporting evidence, uncertainty reasons, matched payment history, and excluded related transactions (duplicates/refunds).
- **Expense Analytics:** `GET /subscriptions/summary` dashboard clearly separating forward-looking estimates from actual historical spend, monthly recurring trend area chart, merchant-wise annualized horizontal bar chart, full breakdown table, and backend calculation assumptions.

---

## Prerequisites

- **Node.js 18+** (verified with Node `v24.12.0` / npm `11.6.2`)
- Running FastAPI backend at `http://127.0.0.1:8000` (see parent `../README.md`)

---

## Installation & Setup

```bash
cd frontend
npm install
```

Copy the environment example if needed (already configured by default for local dev):

```bash
cp .env.example .env
```

`.env.example`:
```env
VITE_API_BASE_URL=http://127.0.0.1:8000
```

---

## Running Locally

### 1. Start the FastAPI Backend (in one terminal)
```powershell
cd ..
.\venv\Scripts\uvicorn.exe main:app --reload --host 127.0.0.1 --port 8000
```

### 2. Start the Vite Frontend (in another terminal)
```powershell
cd frontend
npm run dev
```

Open **http://127.0.0.1:5173** in your browser.

---

## Production Build

```bash
npm run build
npm run preview
```

---

## Backend Endpoints Consumed

- `GET /` — live health check badge
- `POST /transactions/upload` — CSV upload with `file` and `consent=true`
- `GET /transactions` — processed transactions and invalid records
- `POST /subscriptions/detect` — run recurring payment detection
- `GET /subscriptions` — detected recurring & non-recurring candidates
- `GET /subscriptions/summary` — expense statistics, breakdowns & assumptions
- `GET /subscriptions/{merchant}` — merchant detail analysis & excluded related records
