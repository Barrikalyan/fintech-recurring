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


def test_anomalies_requires_auth_and_empty_user(override_get_db: None) -> None:
    client = TestClient(app)
    assert client.get("/anomalies").status_code == 401

    headers = _register_and_login(client, "anom.empty@example.com")
    res = client.get("/anomalies", headers=headers)
    assert res.status_code == 200
    assert res.json()["summary"]["total_alerts"] == 0


def test_anomalies_detects_price_increase_and_outlier(
    override_get_db: None,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    client = TestClient(app)
    headers = _register_and_login(client, "anom.live@example.com")

    csv_data = (
        "transaction_date,transaction_description,transaction_amount,transaction_type,transaction_reference,currency\n"
        "2026-07-05,NETFLIX.COM*MUM,199.00,debit,NF1,INR\n"
        "2026-08-05,NETFLIX.COM*MUM,199.00,debit,NF2,INR\n"
        "2026-09-05,NETFLIX.COM*MUM,199.00,debit,NF3,INR\n"
        "2026-10-05,NETFLIX.COM*MUM,299.00,debit,NF4,INR\n"
        "2026-11-05,NETFLIX.COM*MUM,999.00,debit,NF5,INR\n"
    ).encode("utf-8")

    up = client.post(
        "/transactions/upload",
        headers=headers,
        data={"consent": "true"},
        files={"file": ("anom.csv", csv_data, "text/csv")},
    )
    assert up.status_code == 201
    upload_id = up.json()["upload_id"]

    res = client.get(f"/anomalies?upload_id={upload_id}", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["total_transactions_analyzed"] == 5
    assert body["summary"]["price_increases"] >= 1
    assert body["summary"]["total_alerts"] >= 1


def test_anomalies_export_csv_and_pdf(
    override_get_db: None,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    client = TestClient(app)
    assert client.get("/anomalies/reports/export?format=csv").status_code == 401

    headers = _register_and_login(client, "anom.export@example.com")
    csv_data = (
        "transaction_date,transaction_description,transaction_amount,transaction_type,transaction_reference,currency\n"
        "2026-07-05,NETFLIX.COM*MUM,199.00,debit,EX1,INR\n"
        "2026-08-05,NETFLIX.COM*MUM,199.00,debit,EX2,INR\n"
        "2026-09-05,NETFLIX.COM*MUM,199.00,debit,EX3,INR\n"
        "2026-10-05,NETFLIX.COM*MUM,299.00,debit,EX4,INR\n"
    ).encode("utf-8")

    up = client.post(
        "/transactions/upload",
        headers=headers,
        data={"consent": "true"},
        files={"file": ("anom_export.csv", csv_data, "text/csv")},
    )
    assert up.status_code == 201
    upload_id = up.json()["upload_id"]

    csv_res = client.get(f"/anomalies/reports/export?format=csv&upload_id={upload_id}", headers=headers)
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    csv_text = csv_res.content.decode("utf-8-sig")
    assert "Category,Severity,Merchant" in csv_text
    assert "Netflix" in csv_text or "NETFLIX" in csv_text

    pdf_res = client.get(f"/anomalies/reports/export?format=pdf&upload_id={upload_id}", headers=headers)
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF")


def test_anomalies_investigate_endpoint_with_mocked_tavily(
    override_get_db: None,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(
        "app.services.anomaly_agent._tavily_search_public_pricing",
        lambda merchant: {
            "available": True,
            "query": f"{merchant} subscription plan price increase latest",
            "results": [
                {
                    "title": "Netflix India Plan Pricing",
                    "url": "https://help.netflix.com/en/node/24926",
                    "snippet": "Official plan pricing in India.",
                }
            ],
            "note": "Mocked Tavily public results.",
        },
    )

    client = TestClient(app)
    assert (
        client.post(
            "/anomalies/investigate",
            json={"merchant": "Netflix", "category": "Price Increase"},
        ).status_code
        == 401
    )

    headers = _register_and_login(client, "anom.investigate@example.com")
    csv_data = (
        "transaction_date,transaction_description,transaction_amount,transaction_type,transaction_reference,currency\n"
        "2026-08-05,NETFLIX.COM*MUM,199.00,debit,IN1,INR\n"
        "2026-09-05,NETFLIX.COM*MUM,199.00,debit,IN2,INR\n"
        "2026-10-05,NETFLIX.COM*MUM,299.00,debit,IN3,INR\n"
    ).encode("utf-8")

    up = client.post(
        "/transactions/upload",
        headers=headers,
        data={"consent": "true"},
        files={"file": ("anom_inv.csv", csv_data, "text/csv")},
    )
    assert up.status_code == 201

    res = client.post(
        "/anomalies/investigate",
        headers=headers,
        json={
            "merchant": "Netflix",
            "category": "Price Increase",
            "severity": "High",
            "transaction_date": "2026-10-05",
            "previous_amount": 199.0,
            "current_amount": 299.0,
            "percentage_change": 50.25,
            "reason": "Subscription amount increased from 199 to 299.",
            "suggested_action": "Verify whether your plan tier changed.",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["merchant"] == "Netflix"
    assert body["analysis_source"] == "deterministic_fallback"
    assert "check_historical_merchant_charges" in body["tools_used"]
    assert "search_official_pricing" in body["tools_used"]
    assert body["history"]["charge_count"] == 3
    assert len(body["sources"]) == 1
    assert body["sources"][0]["url"] == "https://help.netflix.com/en/node/24926"
