from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.main import app
from app.models import AuditLog


def _register_and_login(client: TestClient, email: str, name: str = "User") -> dict[str, str]:
    reg = client.post(
        "/auth/register",
        json={"name": name, "email": email, "password": "Password123!"},
    )
    assert reg.status_code == 201
    login = client.post(
        "/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_subscriptions_requires_auth_and_handles_empty_user(override_get_db: None) -> None:
    client = TestClient(app)

    assert client.get("/subscriptions").status_code == 401
    assert client.post("/subscriptions/detect").status_code == 401
    assert client.get("/subscriptions/summary").status_code == 401

    headers = _register_and_login(client, "empty.subs@example.com")
    res = client.get("/subscriptions", headers=headers)
    assert res.status_code == 200
    assert res.json()["total_candidates"] == 0
    assert res.json()["subscriptions"] == []

    summary = client.get("/subscriptions/summary", headers=headers)
    assert summary.status_code == 200
    assert summary.json()["estimates"]["estimated_monthly_recurring_expense"] == 0.0


def test_subscriptions_detect_list_summary_detail_and_isolation(
    override_get_db: None,
    db_session: Session,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    client = TestClient(app)

    headers_a = _register_and_login(client, "subs.a@example.com", "User A")
    headers_b = _register_and_login(client, "subs.b@example.com", "User B")

    csv_data = (
        "transaction_date,transaction_description,transaction_amount,transaction_type,transaction_reference,currency\n"
        "2026-08-05,NETFLIX.COM*MUM,199.00,debit,NF1,INR\n"
        "2026-09-05,NFLX SUBSCRIPTION,199.00,debit,NF2,INR\n"
        "2026-10-05,UPI/DR/412345678901/NETFLIX COM/HDFC/netflix@ybl,299.00,debit,NF3,INR\n"
        "2026-08-07,ACH D- SPOTIFY INDIA-1234567,119.00,debit,SP1,INR\n"
        "2026-09-07,SPOTIFY INDIA,119.00,debit,SP2,INR\n"
        "2026-10-07,SPOTIFY PREMIUM,119.00,debit,SP3,INR\n"
        "2026-10-12,BLINKIT GROCERY,450.00,debit,BL1,INR\n"
    ).encode("utf-8")

    up = client.post(
        "/transactions/upload",
        headers=headers_a,
        data={"consent": "true"},
        files={"file": ("subs.csv", csv_data, "text/csv")},
    )
    assert up.status_code == 201

    detect_res = client.post("/subscriptions/detect", headers=headers_a)
    assert detect_res.status_code == 200
    detect_body = detect_res.json()
    assert detect_body["confirmed_recurring_count"] == 2
    assert detect_body["recurring_candidates_count"] == 2

    # Audit log recorded
    audit = db_session.scalar(
        select(AuditLog).where(AuditLog.action == "SUBSCRIPTION_DETECT")
    )
    assert audit is not None

    # List recurring only
    list_res = client.get("/subscriptions?include_non_recurring=false", headers=headers_a)
    assert list_res.status_code == 200
    assert list_res.json()["returned_count"] == 2

    # Summary endpoint
    sum_res = client.get("/subscriptions/summary", headers=headers_a)
    assert sum_res.status_code == 200
    assert sum_res.json()["estimates"]["estimated_monthly_recurring_expense"] == 418.0
    assert len(sum_res.json()["potential_cost_changes"]) == 1

    # Merchant detail lookup resolves alias + detects price increase
    detail_res = client.get("/subscriptions/netflix.com", headers=headers_a)
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["resolved_merchant"] == "NETFLIX"
    assert detail["subscription"]["frequency"] == "monthly"
    assert detail["subscription"]["amount_analysis"]["price_status"] == "price_increased"

    # Isolation: User B cannot see User A's subscriptions
    assert client.get("/subscriptions", headers=headers_b).json()["total_candidates"] == 0
    assert client.get("/subscriptions/netflix.com", headers=headers_b).status_code == 404
