from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.main import app
from app.models import AuditLog
from app.services import optimization_agent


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


def test_optimization_requires_auth_and_handles_empty_user(override_get_db: None) -> None:
    client = TestClient(app)
    assert client.get("/optimization").status_code == 401
    assert client.post("/optimization/analyze").status_code == 401
    assert client.get("/optimization/preferences").status_code == 401

    headers = _register_and_login(client, "opt.empty@example.com")
    res = client.get("/optimization", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["total_recurring_subscriptions"] == 0
    assert body["estimated_monthly_savings"] == "0.00"
    assert body["overlapping_groups"] == []


def test_optimization_overlaps_potentially_unused_preferences_and_isolation(
    override_get_db: None,
    db_session: Session,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    client = TestClient(app)

    headers_a = _register_and_login(client, "opt.a@example.com", "User A")
    headers_b = _register_and_login(client, "opt.b@example.com", "User B")

    csv_data = (
        "transaction_date,transaction_description,transaction_amount,transaction_type,transaction_reference,currency\n"
        "2026-08-05,GOOGLE*GOOGLE ONE 100GB,130.00,debit,G1,INR\n"
        "2026-09-05,GOOGLE ONE STORAGE,130.00,debit,G2,INR\n"
        "2026-10-05,GOOGLE*GOOGLE ONE 100GB,130.00,debit,G3,INR\n"
        "2026-08-10,DROPBOX*SUBSCRIPTION,150.00,debit,D1,INR\n"
        "2026-09-10,DROPBOX PLUS PLAN,150.00,debit,D2,INR\n"
        "2026-10-10,DROPBOX*BILLING,150.00,debit,D3,INR\n"
        "2026-08-15,NACH/TATA POWER BILL/5512,1400.00,debit,TP1,INR\n"
        "2026-09-15,NACH/TATA POWER BILL/5512,1450.00,debit,TP2,INR\n"
        "2026-10-15,NACH/TATA POWER BILL/5512,1420.00,debit,TP3,INR\n"
    ).encode("utf-8")

    up = client.post(
        "/transactions/upload",
        headers=headers_a,
        data={"consent": "true"},
        files={"file": ("opt.csv", csv_data, "text/csv")},
    )
    assert up.status_code == 201

    # 1. Zero preferences set -> should still detect Cloud & Storage overlap and say potentially unused
    default_res = client.post(
        "/optimization/analyze",
        headers=headers_a,
        json={"use_llm": False},
    )
    assert default_res.status_code == 200
    body = default_res.json()
    assert body["analysis_source"] == "deterministic_fallback"
    assert len(body["overlapping_groups"]) == 1
    assert body["overlapping_groups"][0]["category"] == "Cloud & Storage"
    assert Decimal(body["estimated_monthly_savings"]) > Decimal("0.00")

    # Essential Utilities (TATA POWER) must NOT be flagged as overlap waste
    flagged_merchants = {item["merchant"] for item in body["potentially_unused"]}
    assert "TATA POWER" not in flagged_merchants
    for item in body["potentially_unused"]:
        assert item["usage_status"] == "potentially_unused"
        assert "definitively unused" not in item["reason"].lower()

    # 2. Save optional preferences (target budget + keep Google One + mark Dropbox rarely/low_priority)
    put_prefs = client.put(
        "/optimization/preferences",
        headers=headers_a,
        json={
            "target_monthly_budget": "1500.00",
            "goal": "balanced",
            "subscriptions": [
                {
                    "merchant": "GOOGLE ONE",
                    "usage_level": "frequent",
                    "priority": "essential",
                    "keep": True,
                },
                {
                    "merchant": "DROPBOX",
                    "usage_level": "rarely",
                    "priority": "low_priority",
                    "keep": False,
                },
            ],
        },
    )
    assert put_prefs.status_code == 200
    assert put_prefs.json()["target_monthly_budget"] == "1500.00"

    after_prefs = client.post(
        "/optimization/analyze",
        headers=headers_a,
        json={"use_llm": False},
    )
    assert after_prefs.status_code == 200
    ap = after_prefs.json()
    assert ap["overlapping_groups"][0]["recommended_keep_merchant"] == "GOOGLE ONE"
    assert ap["overlapping_groups"][0]["estimated_monthly_savings"] == "150.00"
    assert ap["budget_gap_monthly"] == "203.33"  # (130.00 + 150.00 + avg(1400,1450,1420)=1423.33) - 1500.00 = 203.33
    assert Decimal(ap["current_monthly_recurring_spend"]) - Decimal("1500.00") == Decimal(ap["budget_gap_monthly"])
    assert ap["estimated_monthly_savings"] == "150.00"
    assert ap["estimated_annual_savings"] == "1800.00"

    # Audit entries recorded
    scan_audits = db_session.scalars(
        select(AuditLog).where(AuditLog.action == "COST_OPTIMIZATION_SCAN")
    ).all()
    assert len(scan_audits) >= 2

    # Isolation: User B sees empty preferences and empty optimization report
    assert client.get("/optimization/preferences", headers=headers_b).json()["subscriptions"] == []
    assert client.get("/optimization", headers=headers_b).json()["total_recurring_subscriptions"] == 0


def test_optimization_langgraph_gemini_mocked_path(
    override_get_db: None,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    monkeypatch.setattr(settings, "gemini_api_key", "fake-gemini-key-for-unit-test")

    class _FakeStructuredLLM:
        def invoke(self, _messages):
            return optimization_agent.LLMAgentNarrative(
                summary_headline="Mocked Gemini found ₹150.00/mo in cloud storage savings.",
                budget_advice="Keep Google One and review Dropbox to reduce monthly spend.",
                recommendations=[
                    optimization_agent.LLMRecommendationItem(
                        merchant="DROPBOX",
                        title="Consolidate cloud storage onto Google One",
                        reason="You are paying for both Google One and Dropbox; review whether Dropbox is still needed.",
                    )
                ],
            )

    class _FakeChatGemini:
        def __init__(self, **_kwargs):
            pass

        def with_structured_output(self, _schema):
            return _FakeStructuredLLM()

    monkeypatch.setattr(optimization_agent, "ChatGoogleGenerativeAI", _FakeChatGemini)

    client = TestClient(app)
    headers = _register_and_login(client, "opt.llm@example.com")

    csv_data = (
        "transaction_date,transaction_description,transaction_amount,transaction_type,transaction_reference,currency\n"
        "2026-08-05,GOOGLE*GOOGLE ONE 100GB,130.00,debit,G1,INR\n"
        "2026-09-05,GOOGLE ONE STORAGE,130.00,debit,G2,INR\n"
        "2026-10-05,GOOGLE*GOOGLE ONE 100GB,130.00,debit,G3,INR\n"
        "2026-08-10,DROPBOX*SUBSCRIPTION,150.00,debit,D1,INR\n"
        "2026-09-10,DROPBOX PLUS PLAN,150.00,debit,D2,INR\n"
        "2026-10-10,DROPBOX*BILLING,150.00,debit,D3,INR\n"
    ).encode("utf-8")

    assert (
        client.post(
            "/transactions/upload",
            headers=headers,
            data={"consent": "true"},
            files={"file": ("llm.csv", csv_data, "text/csv")},
        ).status_code
        == 201
    )

    res = client.post("/optimization/analyze", headers=headers, json={"use_llm": True})
    assert res.status_code == 200
    body = res.json()
    assert body["analysis_source"] == "gemini_langgraph"
    assert "Mocked Gemini" in body["summary_headline"]
    assert body["recommendations"][0]["title"] == "Consolidate cloud storage onto Google One"


def test_combined_overlapping_slips_preserve_recurring_and_single_slip_scope(
    override_get_db: None,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    client = TestClient(app)
    headers = _register_and_login(client, "opt.multislip@example.com")

    slip_family = (
        "transaction_date,transaction_description,transaction_amount,transaction_type,transaction_reference,currency\n"
        "2026-07-08,NETFLIX.COM*MUM,799.00,debit,FAM-NF1,INR\n"
        "2026-08-08,NETFLIX.COM*MUM,799.00,debit,FAM-NF2,INR\n"
        "2026-09-08,NETFLIX.COM*MUM,799.00,debit,FAM-NF3,INR\n"
        "2026-07-12,SPOTIFY INDIA,139.00,debit,FAM-SP1,INR\n"
        "2026-08-12,SPOTIFY INDIA,139.00,debit,FAM-SP2,INR\n"
        "2026-09-12,SPOTIFY INDIA,139.00,debit,FAM-SP3,INR\n"
    ).encode("utf-8")

    slip_student = (
        "transaction_date,transaction_description,transaction_amount,transaction_type,transaction_reference,currency\n"
        "2026-07-04,NETFLIX SUBSCRIPTION,199.00,debit,STU-NF1,INR\n"
        "2026-08-04,NETFLIX SUBSCRIPTION,199.00,debit,STU-NF2,INR\n"
        "2026-09-04,NETFLIX SUBSCRIPTION,199.00,debit,STU-NF3,INR\n"
        "2026-07-15,GOOGLE*YOUTUBEPREMIUM,129.00,debit,STU-YT1,INR\n"
        "2026-08-15,GOOGLE*YOUTUBEPREMIUM,129.00,debit,STU-YT2,INR\n"
        "2026-09-15,GOOGLE*YOUTUBEPREMIUM,129.00,debit,STU-YT3,INR\n"
    ).encode("utf-8")

    up1 = client.post(
        "/transactions/upload",
        headers=headers,
        data={"consent": "true"},
        files={"file": ("family.csv", slip_family, "text/csv")},
    )
    up2 = client.post(
        "/transactions/upload",
        headers=headers,
        data={"consent": "true"},
        files={"file": ("student.csv", slip_student, "text/csv")},
    )
    assert up1.status_code == 201 and up2.status_code == 201
    id_family = up1.json()["upload_id"]

    # Combined mode: both Netflix plans (family & student) remain recurring + overlap detected
    combined_subs = client.get("/subscriptions?include_non_recurring=false", headers=headers)
    assert combined_subs.status_code == 200
    assert combined_subs.json()["returned_count"] == 4

    combined_opt = client.get("/optimization?use_llm=false", headers=headers)
    assert combined_opt.status_code == 200
    cbody = combined_opt.json()
    assert cbody["total_recurring_subscriptions"] == 4
    assert Decimal(cbody["estimated_monthly_savings"]) > Decimal("0.00")
    assert any(g["category"] == "Streaming" for g in cbody["overlapping_groups"])
    assert any(g["overlap_type"] == "cross_bundle" for g in cbody["overlapping_groups"])

    # Single-slip scope: only family slip's 2 recurring subs (Netflix 799 + Spotify 139)
    single_opt = client.get(f"/optimization?use_llm=false&upload_id={id_family}", headers=headers)
    assert single_opt.status_code == 200
    sbody = single_opt.json()
    assert sbody["total_recurring_subscriptions"] == 2
    assert sbody["current_monthly_recurring_spend"] == "938.00"
