from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


def _register_and_login(client: TestClient, email: str) -> dict[str, str]:
    reg = client.post(
        "/auth/register",
        json={"name": "User", "email": email, "password": "Password123!"},
    )
    assert reg.status_code == 201
    login = client.post(
        "/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_orchestrator_requires_auth_and_runs_all_five_agents(
    override_get_db: None,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "tavily_api_key", "")

    client = TestClient(app)
    assert client.post("/orchestrator/investigate", json={"query": "Why was 999 deducted?"}).status_code == 401

    headers_a = _register_and_login(client, "orch.a@example.com")
    headers_b = _register_and_login(client, "orch.b@example.com")

    csv_data = (
        "transaction_date,transaction_description,transaction_amount,transaction_type,transaction_reference,currency\n"
        "2026-07-05,NETFLIX.COM*MUM,199.00,debit,OR1,INR\n"
        "2026-08-05,NETFLIX.COM*MUM,199.00,debit,OR2,INR\n"
        "2026-09-05,NETFLIX.COM*MUM,199.00,debit,OR3,INR\n"
        "2026-10-05,UPI/DR/716897684697/NETFLIX COM/HDFC/netflix@ybl,999.00,debit,OR4,INR\n"
    ).encode("utf-8")

    up = client.post(
        "/transactions/upload",
        headers=headers_a,
        data={"consent": "true"},
        files={"file": ("orch.csv", csv_data, "text/csv")},
    )
    assert up.status_code == 201
    upload_id = up.json()["upload_id"]

    res_a = client.post(
        "/orchestrator/investigate",
        headers=headers_a,
        json={"query": "Why was ₹999 deducted?", "upload_id": upload_id, "enable_tavily": False},
    )
    assert res_a.status_code == 200
    body = res_a.json()
    assert body["parsed_query"]["amount_inr"] == "999.00"
    assert body["analysis_source"] == "deterministic_fallback"
    assert len(body["matched_transactions"]) == 1
    assert body["matched_transactions"][0]["amount"] == "999.00"
    assert body["mandate_findings"]["mandate_registry_connected"] is False
    assert body["mandate_findings"]["rail_detected"] == "UPI/DR"
    assert body["total_duration_ms"] >= 0

    trace_names = [t["agent"] for t in body["agent_trace"]]
    assert trace_names == [
        "Transaction Analysis Agent",
        "Subscription Detection Agent",
        "Anomaly Investigation Agent",
        "Mandate Monitoring Agent",
        "Financial Reporting Agent",
    ]

    # User B must not match User A's ₹999 debit
    res_b = client.post(
        "/orchestrator/investigate",
        headers=headers_b,
        json={"query": "Why was ₹999 deducted?", "enable_tavily": False},
    )
    assert res_b.status_code == 200
    assert len(res_b.json()["matched_transactions"]) == 0


def test_orchestrator_insights_endpoint(
    override_get_db: None,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    monkeypatch.setattr(settings, "gemini_api_key", "")

    client = TestClient(app)
    assert client.get("/orchestrator/insights").status_code == 401

    headers = _register_and_login(client, "orch.insights@example.com")
    csv_data = (
        "transaction_date,transaction_description,transaction_amount,transaction_type,transaction_reference,currency\n"
        "2026-07-05,NETFLIX.COM*MUM,199.00,debit,OI1,INR\n"
        "2026-08-05,NETFLIX.COM*MUM,199.00,debit,OI2,INR\n"
        "2026-09-05,NETFLIX.COM*MUM,299.00,debit,OI3,INR\n"
        "2026-07-10,SPOTIFY INDIA,119.00,debit,OI4,INR\n"
        "2026-08-10,SPOTIFY INDIA,119.00,debit,OI5,INR\n"
        "2026-09-10,SPOTIFY INDIA,119.00,debit,OI6,INR\n"
    ).encode("utf-8")

    up = client.post(
        "/transactions/upload",
        headers=headers,
        data={"consent": "true"},
        files={"file": ("insights.csv", csv_data, "text/csv")},
    )
    assert up.status_code == 201
    upload_id = up.json()["upload_id"]

    res = client.get(f"/orchestrator/insights?upload_id={upload_id}", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["analysis_source"] == "deterministic_fallback"
    assert "headline_summary" in body and len(body["headline_summary"]) > 10
    assert body["snapshot"]["recurring_count"] >= 1
    assert len(body["agent_trace"]) == 5
    assert isinstance(body["insights"], list)
    assert isinstance(body["priority_actions"], list)
