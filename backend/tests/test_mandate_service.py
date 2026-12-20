from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.services.mandate_service import detect_payment_rail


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


def test_detect_payment_rail_patterns() -> None:
    nach = detect_payment_rail("NACH/LIC OF INDIA PREMIUM/8841")
    assert nach["rail_detected"] == "NACH"
    assert nach["autopay_signal"] is True
    assert nach["autopay_confirmed"] is False

    ach = detect_payment_rail("ACH D- SPOTIFY INDIA-1234567")
    assert ach["rail_detected"] == "ACH"
    assert ach["autopay_signal"] is True
    assert ach["autopay_confirmed"] is False

    upi = detect_payment_rail("UPI/DR/716897684697/NETFLIX COM/HDFC/netflix@ybl")
    assert upi["rail_detected"] == "UPI/DR"
    assert upi["autopay_signal"] is False
    assert upi["autopay_confirmed"] is False

    card = detect_payment_rail("NETFLIX.COM*MUM")
    assert card["rail_detected"] == "CARD / MERCHANT"
    assert card["autopay_signal"] is False

    neft = detect_payment_rail("NEFT/RENT PAYMENT/1234")
    assert neft["rail_detected"] == "NEFT"
    assert neft["autopay_signal"] is False

    empty = detect_payment_rail("")
    assert empty["rail_detected"] == "UNKNOWN"


def test_mandate_endpoints_require_auth_and_report_signals(
    override_get_db: None,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    client = TestClient(app)

    assert client.get("/mandates/signals").status_code == 401
    assert client.get("/mandates/signals/merchant?merchant=Netflix").status_code == 401

    headers_a = _register_and_login(client, "mandate.a@example.com")
    headers_b = _register_and_login(client, "mandate.b@example.com")

    csv_data = (
        "transaction_date,transaction_description,transaction_amount,transaction_type,transaction_reference,currency\n"
        "2026-08-05,ACH D- SPOTIFY INDIA-111,119.00,debit,M1,INR\n"
        "2026-09-05,ACH D- SPOTIFY INDIA-222,119.00,debit,M2,INR\n"
        "2026-10-05,ACH D- SPOTIFY INDIA-333,119.00,debit,M3,INR\n"
        "2026-08-10,UPI/DR/716897684697/NETFLIX COM/HDFC/netflix@ybl,199.00,debit,M4,INR\n"
        "2026-09-10,NETFLIX.COM*MUM,199.00,debit,M5,INR\n"
        "2026-10-10,NETFLIX.COM*MUM,199.00,debit,M6,INR\n"
    ).encode("utf-8")

    up = client.post(
        "/transactions/upload",
        headers=headers_a,
        data={"consent": "true"},
        files={"file": ("mandates.csv", csv_data, "text/csv")},
    )
    assert up.status_code == 201
    upload_id = up.json()["upload_id"]

    res_a = client.get(f"/mandates/signals?upload_id={upload_id}", headers=headers_a)
    assert res_a.status_code == 200
    body = res_a.json()
    assert body["mandate_registry_connected"] is False
    assert body["limit_check_available"] is False
    assert body["total_recurring_checked"] >= 1

    spot = client.get("/mandates/signals/merchant?merchant=Spotify", headers=headers_a)
    assert spot.status_code == 200
    assert spot.json()["rail_detected"] == "ACH"
    assert spot.json()["autopay_signal"] is True
    assert spot.json()["autopay_confirmed"] is False

    nf = client.get("/mandates/signals/merchant?merchant=Netflix", headers=headers_a)
    assert nf.status_code == 200
    assert nf.json()["transactions_checked"] == 3
    assert nf.json()["autopay_signal"] is False
    assert nf.json()["autopay_confirmed"] is False

    # User B must not see User A's transactions
    nf_b = client.get("/mandates/signals/merchant?merchant=Netflix", headers=headers_b)
    assert nf_b.status_code == 200
    assert nf_b.json()["transactions_checked"] == 0
