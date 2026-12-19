"""End-to-end API tests for all FastAPI endpoints."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from main import app
from storage.repository import LocalJSONRepository, get_repository


SAMPLE_CSV = Path(__file__).resolve().parent.parent / "data" / "sample_transactions.csv"


@pytest.fixture
def client(tmp_path):
    test_repo = LocalJSONRepository(store_dir=tmp_path / "store")
    app.dependency_overrides[get_repository] = lambda: test_repo
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_health_check(client):
    resp = client.get("/")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "healthy"
    assert body["service"] == "smart-subscription-detection"


def test_upload_requires_consent_and_csv(client):
    # Missing consent
    resp = client.post(
        "/transactions/upload",
        files={"file": ("sample.csv", SAMPLE_CSV.read_bytes(), "text/csv")},
        data={"consent": "false"},
    )
    assert resp.status_code == 400
    assert "consent" in resp.json()["detail"].lower()

    # Non-CSV extension rejected
    resp = client.post(
        "/transactions/upload",
        files={"file": ("notes.txt", b"hello", "text/plain")},
        data={"consent": "true"},
    )
    assert resp.status_code == 400
    assert "csv" in resp.json()["detail"].lower()


def test_full_api_workflow(client):
    # Before upload/detection -> 404
    assert client.post("/subscriptions/detect").status_code == 404
    assert client.get("/subscriptions").status_code == 404
    assert client.get("/subscriptions/summary").status_code == 404

    # 1. Upload sample CSV
    upload_resp = client.post(
        "/transactions/upload",
        files={"file": ("sample_transactions.csv", SAMPLE_CSV.read_bytes(), "text/csv")},
        data={"consent": "true"},
    )
    assert upload_resp.status_code == 201
    upload_data = upload_resp.json()
    assert upload_data["consent_confirmed"] is True
    assert upload_data["invalid_count"] == 6
    assert upload_data["duplicate_count"] == 3
    assert upload_data["credit_count"] == 6
    assert upload_data["refund_count"] == 3

    # 2. Retrieve processed transactions
    txns_resp = client.get("/transactions?transaction_type=debit&include_duplicates=false")
    assert txns_resp.status_code == 200
    txns_data = txns_resp.json()
    assert txns_data["returned_count"] > 0
    assert all(t["transaction_type"] == "debit" for t in txns_data["transactions"])
    assert all(t["is_duplicate"] is False for t in txns_data["transactions"])

    # 3. Run detection
    detect_resp = client.post("/subscriptions/detect")
    assert detect_resp.status_code == 200
    detect_data = detect_resp.json()
    assert detect_data["confirmed_recurring_count"] >= 8
    assert detect_data["recurring_candidates_count"] >= 10

    # 4. List subscriptions (recurring only)
    subs_resp = client.get("/subscriptions?include_non_recurring=false")
    assert subs_resp.status_code == 200
    subs_data = subs_resp.json()
    assert subs_data["returned_count"] == detect_data["recurring_candidates_count"]
    for sub in subs_data["subscriptions"]:
        assert 0.0 <= sub["confidence"]["confidence_score"] <= 100.0
        assert sub["explanation"]

    # 5. Summary endpoint
    summary_resp = client.get("/subscriptions/summary")
    assert summary_resp.status_code == 200
    summary = summary_resp.json()
    assert summary["estimates"]["estimated_monthly_recurring_expense"] > 0
    assert summary["estimates"]["estimated_annual_recurring_expense"] == pytest.approx(
        summary["estimates"]["estimated_monthly_recurring_expense"] * 12.0, abs=0.05
    )
    assert summary["actual_historical_expenditure"]["actual_recurring_spend"] > 0
    assert len(summary["potential_cost_changes"]) >= 2

    # 6. Merchant detail lookup (case-insensitive & alias resolution!)
    netflix_resp = client.get("/subscriptions/netflix.com")
    assert netflix_resp.status_code == 200
    netflix_data = netflix_resp.json()
    assert netflix_data["resolved_merchant"] == "NETFLIX"
    sub = netflix_data["subscription"]
    assert sub["frequency"] == "monthly"
    assert sub["transaction_count"] == 3
    assert sub["amount_analysis"]["price_status"] == "price_increased"
    assert sub["amount_analysis"]["percentage_change"] == 50.25
    # Verify excluded duplicate + refund are transparently surfaced
    reasons = {r["exclusion_reason"] for r in netflix_data["excluded_related_transactions"]}
    assert "exact_duplicate" in reasons
    assert "refund_credit" in reasons

    # Unknown merchant not in upload -> 404
    assert client.get("/subscriptions/DOES_NOT_EXIST_XYZ").status_code == 404
