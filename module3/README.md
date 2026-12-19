# Module 3: AI-Powered Price Increase and Anomaly Detection

A complete FastAPI + React application that analyzes recurring payment transaction history for:

- Subscription price increases
- Possible duplicate payments
- Unusual or suspicious amounts
- Recent billing changes

The application uses SQLite for persistence and Scikit-learn Isolation Forest for ML-assisted anomaly detection, with a rule-based fallback for small datasets.

## Technology Stack

- Backend: Python, FastAPI, Pandas, NumPy, Scikit-learn, Pydantic, SQLAlchemy
- Frontend: React, Vite, JavaScript, Tailwind CSS, Recharts
- Storage: SQLite
- Tests: pytest and FastAPI TestClient
- Reports: CSV and PDF
- Investigation: LangGraph, LangChain Google Gemini, and Tavily Search API

## Folder Structure

```text
module3/
├── backend/
│   ├── data/
│   ├── database/
│   ├── routes/
│   ├── services/
│   ├── agent/
│   ├── tests/
│   ├── main.py
│   ├── schemas.py
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── services/
│   │   ├── App.jsx
│   │   ├── main.jsx
│   │   └── styles.css
│   └── package.json
├── sample_data/transactions.csv
└── README.md
```

## Install and Run

### 1. Backend

From the workspace root:

```powershell
cd module3\backend
C:\Users\harik\OneDrive\c++\Desktop\MiracleHackathon\venv\Scripts\python.exe -m pip install -r requirements.txt
C:\Users\harik\OneDrive\c++\Desktop\MiracleHackathon\venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

API documentation is available at `http://127.0.0.1:8000/docs`.

### AI investigation configuration

The alert investigation graph uses read-only transaction and alert queries. Copy `backend/.env.example` to `backend/.env` and replace the placeholders with newly issued credentials. Never commit `.env` or put keys in frontend code. The backend loads that file when it starts.

```powershell
Copy-Item backend\.env.example backend\.env
notepad backend\.env
```

To have Gemini interpret the transaction evidence, set `GEMINI_SHARE_TRANSACTION_DATA=true` only after deciding to share the minimized context (merchant, amounts, currency, dates, and public source snippets) with Google. Transaction IDs and payment methods are never included. If disabled, Gemini gets derived finding flags only. Tavily is queried only for price-increase alerts from a small recognized public-provider allowlist and receives a public provider/country pricing query, not transaction details or arbitrary merchant names. If either integration is unavailable, the investigation identifies the limitation; Gemini outages use a clearly labeled evidence-only summary. Credentials previously exposed in repository snapshots should be revoked and replaced before use.

Run the backend and frontend in separate terminals. The dashboard's “Analyze transactions” action requires the FastAPI backend to be running at `http://127.0.0.1:8000`.

`evidence_completeness` is the fraction of workflow-specific comparison checks supported by stored data. It is not a fraud probability or confidence score.

### 2. Frontend

Open another terminal:

```powershell
cd module3\frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`.

## Run Tests

```powershell
cd module3\backend
C:\Users\harik\OneDrive\c++\Desktop\MiracleHackathon\venv\Scripts\python.exe -m pytest -q
```

## API Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/` | API metadata |
| GET | `/health` | Database health |
| POST | `/api/transactions/upload` | Upload and validate a CSV |
| GET | `/api/transactions` | Retrieve/filter transactions |
| DELETE | `/api/transactions` | Clear demo data |
| GET | `/api/transactions/sample-csv` | Download sample CSV |
| POST | `/api/analyze` | Run all detectors |
| GET | `/api/alerts` | Retrieve/filter alerts |
| GET | `/api/summary` | Dashboard summary and charts |
| POST | `/api/agent/investigate` | Investigate a stored alert using LangGraph |
| GET | `/api/agent/investigations/{investigation_id}` | Retrieve a stored investigation report |
| GET | `/api/reports/export` | Export CSV or PDF |

Example request:

```json
{
  "detection_id": "ALT-0001",
  "detection_type": "price_increase"
}
```

Subscription and mandate-specific records are not currently modeled in Module 3. Investigations use transaction history as a subscription proxy and explicitly report mandate limits as unavailable rather than inferring authorization.

## CSV Format

Required columns:

```csv
transaction_id,merchant,amount,date
TXN-1001,Netflix,199,2026-07-05
```

Optional columns: `category`, `payment_method`, `description`, `currency`.

Dates accept ISO and several common day/month formats. Merchant names are normalized and sensitive text is redacted. Positive, finite numeric amounts are required.

Each CSV upload containing valid rows replaces the current transaction dataset and clears its alerts, analysis runs, and investigations. Files with no valid rows do not replace the current dataset.

## Severity Configuration

Thresholds are defined in `backend/config.py`.

- Price increase: High at >=30% or >=₹500; Medium at >=10% or >=₹100.
- Duplicate: High at 3 matches or >=₹1000; Medium at >=₹100.
- Anomaly: High at risk score >=0.75 or >=3x median; Medium at >=0.50 or >=2x median.

Lower findings are classified as Low. A possible duplicate or anomaly is for review and is not a confirmed fraud finding.

## Usage

1. Start the backend and frontend.
2. Upload `sample_data/transactions.csv`, or use the dashboard browse control.
3. Select **Analyze transactions**.
4. Review dashboard statistics, charts, alerts, and transaction statuses.
5. Use the Alerts page for filtering and details.
6. Export findings or the PDF summary from Reports.

## Limitations

- Isolation Forest requires sufficient varied data and falls back to a rule-based method for small/uniform datasets.
- Detection is based on transaction history and cannot confirm authorization or fraud.
- The SQLite database is local and intended for hackathon/demo use.
- No payment credentials or banking secrets are stored.
