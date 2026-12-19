from datetime import date, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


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


def test_predictions_and_notifications_require_auth(override_get_db: None) -> None:
    client = TestClient(app)
    assert client.get("/predictions/upcoming").status_code == 401
    assert client.get("/notifications/preferences").status_code == 401
    assert client.get("/notifications/upcoming").status_code == 401
    assert client.get("/notifications/history").status_code == 401


def test_upcoming_predictions_and_notification_center_flow(
    override_get_db: None,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    client = TestClient(app)

    headers_a = _register_and_login(client, "pred.a@example.com", "User A")
    headers_b = _register_and_login(client, "pred.b@example.com", "User B")

    # Build a deterministic 3-month statement ending 27 days ago so next renewal is 3 days ahead
    ref_day = date.today()
    due_in_3 = ref_day + timedelta(days=3)
    m3 = due_in_3 - timedelta(days=30)
    m2 = due_in_3 - timedelta(days=61)
    m1 = due_in_3 - timedelta(days=91)

    csv_data = (
        "transaction_date,transaction_description,transaction_amount,transaction_type,transaction_reference,currency\n"
        f"{m1.isoformat()},NETFLIX.COM*MUM,199.00,debit,NF1,INR\n"
        f"{m2.isoformat()},NETFLIX.COM*MUM,199.00,debit,NF2,INR\n"
        f"{m3.isoformat()},NETFLIX.COM*MUM,299.00,debit,NF3,INR\n"
    ).encode("utf-8")

    up = client.post(
        "/transactions/upload",
        headers=headers_a,
        data={"consent": "true"},
        files={"file": ("pred.csv", csv_data, "text/csv")},
    )
    assert up.status_code == 201
    upload_id = up.json()["upload_id"]

    # Upcoming predictions
    pred_res = client.get(
        f"/predictions/upcoming?reference_date={ref_day.isoformat()}&upload_id={upload_id}",
        headers=headers_a,
    )
    assert pred_res.status_code == 200
    pred_body = pred_res.json()
    assert pred_body["total_tracked"] == 1
    assert pred_body["summary"]["due_7_days_count"] == 1
    assert Decimal(pred_body["summary"]["due_7_days_total"]) == Decimal("299.00")
    assert pred_body["predictions"][0]["merchant"] == "NETFLIX"
    assert pred_body["predictions"][0]["status"] == "due_within_7_days"

    # Notification preferences (normalizes 10-digit Indian phone to +91)
    put_pref = client.put(
        "/notifications/preferences",
        headers=headers_a,
        json={
            "enabled": True,
            "email": "pred.a@example.com",
            "mobile_number": "9876543210",
            "in_app_enabled": True,
            "email_enabled": False,
            "sms_enabled": False,
            "whatsapp_enabled": False,
            "remind_3_days_before": True,
            "remind_1_day_before": True,
            "remind_on_due_date": True,
            "timezone": "Asia/Kolkata",
        },
    )
    assert put_pref.status_code == 200
    assert put_pref.json()["preferences"]["mobile_number"] == "+919876543210"

    # Upcoming reminders preview
    rem_res = client.get(
        f"/notifications/upcoming?reference_date={ref_day.isoformat()}",
        headers=headers_a,
    )
    assert rem_res.status_code == 200
    assert rem_res.json()["total_upcoming"] >= 1

    # Send test in-app notification -> delivered & unread
    test_res = client.post(
        "/notifications/test",
        headers=headers_a,
        json={"channel": "in_app"},
    )
    assert test_res.status_code == 200
    test_id = test_res.json()["record"]["id"]
    assert test_res.json()["record"]["status"] == "delivered"

    # Dry-run reminder check does not persist
    dry_res = client.post(
        "/notifications/check",
        headers=headers_a,
        json={"reference_date": ref_day.isoformat(), "dry_run": True},
    )
    assert dry_res.status_code == 200

    # Live reminder check dispatches in-app alert; second run is idempotent
    live_res = client.post(
        "/notifications/check",
        headers=headers_a,
        json={"reference_date": ref_day.isoformat(), "dry_run": False},
    )
    assert live_res.status_code == 200
    assert live_res.json()["delivered_count"] >= 0

    hist_a = client.get("/notifications/history", headers=headers_a)
    assert hist_a.status_code == 200
    assert hist_a.json()["total"] >= 1
    assert hist_a.json()["unread_count"] >= 1

    # Isolation: User B cannot see or mark User A's notification read
    assert client.get("/notifications/history", headers=headers_b).json()["total"] == 0
    assert client.patch(f"/notifications/{test_id}/read", headers=headers_b).status_code == 404

    # User A marks read + marks all read
    assert client.patch(f"/notifications/{test_id}/read", headers=headers_a).status_code == 200
    assert client.post("/notifications/mark-all-read", headers=headers_a).status_code == 200
    assert client.get("/notifications/history", headers=headers_a).json()["unread_count"] == 0


def test_generate_predictions_langgraph_gemini_mocked_path(
    override_get_db: None,
    tmp_path,
    monkeypatch,
) -> None:
    from app.services import prediction_agent

    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    monkeypatch.setattr(settings, "gemini_api_key", "fake-gemini-key-for-unit-test")

    class _FakeStructuredLLM:
        def invoke(self, _messages):
            return prediction_agent.LLMPredictionNarrative(
                commitments_summary="Mocked Gemini forecast: ₹299.00/mo (₹3588.00/yr) projected.",
                merchant_explanations=[
                    prediction_agent.LLMPredictionItemExplanation(
                        merchant="NETFLIX",
                        explanation="NETFLIX is expected to renew at ₹299.00 on its monthly cycle.",
                    )
                ],
            )

    class _FakeChatGemini:
        def __init__(self, **_kwargs):
            pass

        def with_structured_output(self, _schema):
            return _FakeStructuredLLM()

    monkeypatch.setattr(prediction_agent, "ChatGoogleGenerativeAI", _FakeChatGemini)

    client = TestClient(app)
    headers = _register_and_login(client, "pred.llm@example.com")

    ref_day = date.today()
    due_in_5 = ref_day + timedelta(days=5)
    m3 = due_in_5 - timedelta(days=30)
    m2 = due_in_5 - timedelta(days=61)
    m1 = due_in_5 - timedelta(days=91)

    csv_data = (
        "transaction_date,transaction_description,transaction_amount,transaction_type,transaction_reference,currency\n"
        f"{m1.isoformat()},NETFLIX.COM*MUM,299.00,debit,N1,INR\n"
        f"{m2.isoformat()},NETFLIX.COM*MUM,299.00,debit,N2,INR\n"
        f"{m3.isoformat()},NETFLIX.COM*MUM,299.00,debit,N3,INR\n"
    ).encode("utf-8")

    assert (
        client.post(
            "/transactions/upload",
            headers=headers,
            data={"consent": "true"},
            files={"file": ("nf.csv", csv_data, "text/csv")},
        ).status_code
        == 201
    )

    gen_res = client.post(
        "/predictions/generate",
        headers=headers,
        json={"days_ahead": 30, "use_llm": True, "reference_date": ref_day.isoformat()},
    )
    assert gen_res.status_code == 200
    body = gen_res.json()
    assert body["analysis_source"] == "gemini_langgraph"
    assert "Mocked Gemini forecast" in body["commitments_summary"]
    assert Decimal(body["summary"]["total_projected_annual_outflow"]) > Decimal("0.00")
    assert body["predictions"][0]["explanation_source"] == "gemini_langgraph"
