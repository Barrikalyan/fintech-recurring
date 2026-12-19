"""
FastAPI application entry point for Module 3:
Price Increase and Anomaly Detection System.
"""

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from config import DEFAULT_CURRENCY, SEVERITY_THRESHOLDS
from database.db import SessionLocal, init_db
from routes.alerts import router as alerts_router
from routes.agent import router as agent_router
from routes.reports import router as reports_router
from routes.transactions import router as transactions_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Module 3 – Price Increase & Anomaly Detection API",
    description=(
        "AI-Powered Recurring Payment and E-Mandate Management Agent (Module 3). "
        "Detects subscription price increases, possible duplicate payments, and unusual "
        "transaction amounts using Isolation Forest with rule-based fallback."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# Enable CORS for local Vite/React development servers and integration clients
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5175",
        "http://127.0.0.1:5175",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(transactions_router)
app.include_router(alerts_router)
app.include_router(agent_router)
app.include_router(reports_router)


@app.get("/", tags=["System"])
def get_api_info():
    """API metadata and integration overview."""
    return {
        "module": "Module 3 – Price Increase and Anomaly Detection",
        "project": "AI-Powered Recurring Payment and E-Mandate Management Agent",
        "version": "1.0.0",
        "default_currency": DEFAULT_CURRENCY,
        "docs_url": "/docs",
        "endpoints": [
            "GET /",
            "GET /health",
            "POST /api/transactions/upload",
            "GET /api/transactions",
            "DELETE /api/transactions",
            "GET /api/transactions/sample-csv",
            "POST /api/analyze",
            "GET /api/alerts",
            "GET /api/summary",
            "POST /api/agent/investigate",
            "GET /api/agent/investigations/{investigation_id}",
            "GET /api/reports/export",
        ],
        "severity_thresholds": SEVERITY_THRESHOLDS,
    }


@app.get("/health", tags=["System"])
def health_check():
    """Verify service and SQLite database connectivity."""
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        db_status = "connected"
    finally:
        db.close()

    return {
        "status": "healthy",
        "database": db_status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
