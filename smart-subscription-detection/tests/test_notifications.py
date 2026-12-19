"""Automated tests for single-user Twilio SMS & WhatsApp notification alerts.

Uses mocked Twilio clients exclusively — no real SMS or WhatsApp messages are sent.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from main import app
from routes.notification_routes import get_notification_service
from services.due_date_service import DueDateService, advance_due_date
from services.email_service import EmailService
from services.notification_service import NotificationService
from services.sms_service import SMSService
from services.twilio_sms_service import TwilioSMSService, map_twilio_status
from services.whatsapp_service import WhatsAppService
from storage.notification_repository import NotificationRepository
from storage.repository import LocalJSONRepository


class _FakeMessages:
    def __init__(self, *, status: str = "queued", sid: str = "SM_TEST_123", exc: Exception | None = None):
        self.status = status
        self.sid = sid
        self.exc = exc
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc is not None:
            raise self.exc
        return SimpleNamespace(status=self.status, sid=self.sid)


class _FakeTwilioClient:
    def __init__(self, messages: _FakeMessages):
        self.messages = messages


def _seed_sample_detections(tx_repo: LocalJSONRepository) -> None:
    candidates = [
        {
            "merchant": "NETFLIX",
            "category": "Streaming",
            "currency": "INR",
            "frequency": "monthly",
            "classification": "strong_recurring_candidate",
            "is_recurring_candidate": True,
            "is_confirmed_recurring": True,
            "transaction_count": 4,
            "payment_dates": ["2026-09-25", "2026-10-25", "2026-11-25", "2026-12-25"],
            "next_expected_date": "2026-12-25",
            "amount_analysis": {"latest_amount": 299.0, "average_amount": 299.0, "price_status": "stable"},
            "confidence": {"confidence_score": 92.0},
        },
        {
            "merchant": "ONE TIME SHOP",
            "category": "Shopping",
            "currency": "INR",
            "frequency": "one_time",
            "classification": "insufficient_evidence",
            "is_recurring_candidate": False,
            "is_confirmed_recurring": False,
            "transaction_count": 1,
            "payment_dates": ["2026-12-20"],
            "next_expected_date": "2026-12-23",
            "amount_analysis": {"latest_amount": 999.0, "average_amount": 999.0, "price_status": "single_payment"},
            "confidence": {"confidence_score": 20.0},
        },
    ]
    tx_repo.save_detection_results(candidates, {"currency": "INR"})


def test_due_date_calendar_advancement():
    # Weekly & biweekly
    assert advance_due_date(date(2026, 12, 10), "weekly", reference_date=date(2026, 12, 19)) == date(2026, 12, 24)
    assert advance_due_date(date(2026, 12, 1), "biweekly", reference_date=date(2026, 12, 19)) == date(2026, 12, 29)
    # Monthly month-end clamping: 31 Dec -> 31 Jan -> 28 Feb -> 31 Mar
    assert advance_due_date(date(2026, 12, 31), "monthly", reference_date=date(2027, 1, 1), anchor_day=31) == date(2027, 1, 31)
    assert advance_due_date(date(2027, 1, 31), "monthly", reference_date=date(2027, 2, 1), anchor_day=31) == date(2027, 2, 28)
    assert advance_due_date(date(2027, 2, 28), "monthly", reference_date=date(2027, 3, 1), anchor_day=31) == date(2027, 3, 31)
    # Quarterly & yearly
    assert advance_due_date(date(2026, 9, 10), "quarterly", reference_date=date(2026, 12, 1)) == date(2026, 12, 10)
    assert advance_due_date(date(2025, 1, 10), "yearly", reference_date=date(2026, 12, 1)) == date(2027, 1, 10)


def test_status_mapping_never_fabricates_delivery():
    assert map_twilio_status("queued") == "sent"
    assert map_twilio_status("sent") == "sent"
    assert map_twilio_status("delivered") == "delivered"
    assert map_twilio_status("failed") == "failed"
    assert map_twilio_status("undelivered") == "failed"


def test_reminder_intervals_and_duplicate_prevention(tmp_path: Path):
    tx_repo = LocalJSONRepository(store_dir=tmp_path / "tx")
    notif_repo = NotificationRepository(store_dir=tmp_path / "notif")
    _seed_sample_detections(tx_repo)

    sms_msgs = _FakeMessages(status="queued", sid="SM_1")
    wa_msgs = _FakeMessages(status="delivered", sid="WA_1")

    service = NotificationService(
        notif_repo=notif_repo,
        tx_repo=tx_repo,
        due_date_service=DueDateService(module4_base_url=""),
        sms_service=TwilioSMSService(
            account_sid="AC_TEST",
            auth_token="TOKEN_TEST",
            from_number="+15005550006",
            client_factory=lambda _sid, _tok: _FakeTwilioClient(sms_msgs),
        ),
        whatsapp_service=WhatsAppService(
            account_sid="AC_TEST",
            auth_token="TOKEN_TEST",
            from_whatsapp="whatsapp:+14155238886",
            client_factory=lambda _sid, _tok: _FakeTwilioClient(wa_msgs),
        ),
    )

    from schemas.notification_schema import NotificationPreferencesSchema

    service.save_preferences(
        NotificationPreferencesSchema(
            enabled=True,
            mobile_number="9876543210",
            sms_enabled=True,
            whatsapp_enabled=True,
            remind_3_days_before=True,
            remind_1_day_before=True,
            remind_on_due_date=True,
        )
    )

    # 3 days before (2026-12-22 for due 2026-12-25) -> sends SMS (sent) + WA (delivered)
    r3 = service.check_and_send_reminders(reference_date=date(2026, 12, 22))
    assert r3["sent_count"] == 1
    assert r3["delivered_count"] == 1
    assert r3["failed_count"] == 0
    assert r3["skipped_count"] == 0
    assert len(sms_msgs.calls) == 1
    assert "₹299" in sms_msgs.calls[0]["body"]
    assert "25 Dec 2026" in sms_msgs.calls[0]["body"]
    assert "3 days remaining" in sms_msgs.calls[0]["body"]

    # Re-run on same day -> duplicates MUST be skipped
    r3_dup = service.check_and_send_reminders(reference_date=date(2026, 12, 22))
    assert r3_dup["sent_count"] == 0
    assert r3_dup["delivered_count"] == 0
    assert r3_dup["skipped_count"] == 2
    assert len(sms_msgs.calls) == 1
    assert len(wa_msgs.calls) == 1

    # 1 day before (2026-12-24) -> sends again
    r1 = service.check_and_send_reminders(reference_date=date(2026, 12, 24))
    assert r1["sent_count"] == 1
    assert r1["delivered_count"] == 1

    # On due date (2026-12-25) -> sends again
    r0 = service.check_and_send_reminders(reference_date=date(2026, 12, 25))
    assert r0["sent_count"] == 1
    assert r0["delivered_count"] == 1

    # Unreliable one-time merchant was never notified
    assert all(rec["merchant"] == "NETFLIX" for rec in notif_repo.get_history())


def test_failed_twilio_handling_and_api_endpoints(tmp_path: Path):
    tx_repo = LocalJSONRepository(store_dir=tmp_path / "tx")
    notif_repo = NotificationRepository(store_dir=tmp_path / "notif")
    _seed_sample_detections(tx_repo)

    failing_msgs = _FakeMessages(exc=RuntimeError("Twilio 21211 invalid To number"))
    wa_ok_msgs = _FakeMessages(status="queued", sid="WA_OK")

    svc = NotificationService(
        notif_repo=notif_repo,
        tx_repo=tx_repo,
        due_date_service=DueDateService(module4_base_url=""),
        sms_service=TwilioSMSService(
            account_sid="AC_SECRET",
            auth_token="AUTH_SECRET",
            from_number="+15005550006",
            client_factory=lambda _sid, _tok: _FakeTwilioClient(failing_msgs),
        ),
        whatsapp_service=WhatsAppService(
            account_sid="AC_SECRET",
            auth_token="AUTH_SECRET",
            from_whatsapp="whatsapp:+14155238886",
            client_factory=lambda _sid, _tok: _FakeTwilioClient(wa_ok_msgs),
        ),
    )

    app.dependency_overrides[get_notification_service] = lambda: svc
    client = TestClient(app)
    try:
        # Update preferences
        put_resp = client.put(
            "/notifications/preferences",
            json={
                "enabled": True,
                "mobile_number": "9876543210",
                "whatsapp_number": "",
                "sms_enabled": True,
                "whatsapp_enabled": True,
                "remind_3_days_before": True,
                "remind_1_day_before": True,
                "remind_on_due_date": True,
            },
        )
        assert put_resp.status_code == 200
        body = put_resp.json()
        assert body["preferences"]["mobile_number"] == "+919876543210"
        assert body["preferences"]["whatsapp_number"] == "+919876543210"
        assert "AC_SECRET" not in put_resp.text
        assert "AUTH_SECRET" not in put_resp.text

        # Test SMS failure is captured cleanly without crashing
        test_sms = client.post("/notifications/test", json={"channel": "sms"})
        assert test_sms.status_code == 200
        assert test_sms.json()["record"]["status"] == "failed"
        assert "21211" in test_sms.json()["record"]["error_message"]

        # Test WhatsApp reports 'sent' (not fabricated 'delivered')
        test_wa = client.post("/notifications/test", json={"channel": "whatsapp"})
        assert test_wa.status_code == 200
        assert test_wa.json()["record"]["status"] == "sent"

        # Upcoming reminders skips unreliable one-time merchant
        up = client.get("/notifications/upcoming", params={"reference_date": "2026-12-20"})
        assert up.status_code == 200
        assert up.json()["total_upcoming"] == 1
        assert up.json()["skipped_unreliable_count"] == 1
        assert up.json()["reminders"][0]["merchant"] == "NETFLIX"

        # History contains both test records
        hist = client.get("/notifications/history")
        assert hist.status_code == 200
        assert hist.json()["total"] == 2
    finally:
        app.dependency_overrides.clear()


def test_same_sender_recipient_guard_and_whatsapp_content_sid():
    sms_msgs = _FakeMessages()
    sms = TwilioSMSService(
        account_sid="AC123",
        auth_token="AUTH123",
        from_number="+916302348336",
        client_factory=lambda _s, _t: _FakeTwilioClient(sms_msgs),
    )
    res_sms = sms.send_sms("+916302348336", "Test")
    assert res_sms.status == "failed"
    assert "cannot be the same as the recipient" in (res_sms.error_message or "")
    assert len(sms_msgs.calls) == 0

    wa_msgs = _FakeMessages()
    wa_same = WhatsAppService(
        account_sid="AC123",
        auth_token="AUTH123",
        from_whatsapp="whatsapp:+916302348336",
        client_factory=lambda _s, _t: _FakeTwilioClient(wa_msgs),
    )
    res_wa_same = wa_same.send_whatsapp("+916302348336", "Test")
    assert res_wa_same.status == "failed"
    assert "cannot be the same as the recipient" in (res_wa_same.error_message or "")
    assert len(wa_msgs.calls) == 0

    wa_tpl = WhatsAppService(
        account_sid="AC123",
        auth_token="AUTH123",
        from_whatsapp="whatsapp:+14155238886",
        content_sid="HX1234567890",
        client_factory=lambda _s, _t: _FakeTwilioClient(wa_msgs),
    )
    res_wa_tpl = wa_tpl.send_whatsapp("+916302348336", "Hello template")
    assert res_wa_tpl.status == "sent"
    assert len(wa_msgs.calls) == 1
    assert wa_msgs.calls[0]["content_sid"] == "HX1234567890"
    assert '"Hello template"' in wa_msgs.calls[0]["content_variables"]
    assert "body" not in wa_msgs.calls[0]


def test_email_smtp_and_alternative_sms_providers(tmp_path: Path):
    sent_emails = []

    class _FakeSMTP:
        def __init__(self, _host: str, _port: int):
            self.tls = False
            self.logged_in = None

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def starttls(self):
            self.tls = True

        def login(self, user: str, pwd: str):
            self.logged_in = (user, pwd)

        def send_message(self, msg):
            sent_emails.append(msg)

    email_svc = EmailService(
        host="smtp.gmail.com",
        port=587,
        username="sender@gmail.com",
        password="app-password",
        from_email="sender@gmail.com",
        use_tls=True,
        smtp_factory=lambda h, p: _FakeSMTP(h, p),
    )
    email_res = email_svc.send_email("user@example.com", "Test Subject", "Test Body")
    assert email_res.status == "sent"
    assert email_res.provider_status == "smtp_accepted"
    assert len(sent_emails) == 1
    assert sent_emails[0]["To"] == "user@example.com"

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload
            self.text = str(payload)

        def json(self):
            return self._payload

    fast2sms_calls = []

    def _fake_fast2sms_post(url, **kwargs):
        fast2sms_calls.append((url, kwargs))
        return _FakeResp(200, {"return": True, "request_id": "f2s_123"})

    sms_f2s = SMSService(
        provider="fast2sms",
        fast2sms_api_key="F2S_KEY",
        http_post=_fake_fast2sms_post,
    )
    f2s_res = sms_f2s.send_sms("+916302348336", "Hello Fast2SMS")
    assert f2s_res.status == "sent"
    assert f2s_res.provider_sid == "f2s_123"
    assert fast2sms_calls[0][1]["json"]["numbers"] == "6302348336"

    textbelt_calls = []

    def _fake_textbelt_post(url, **kwargs):
        textbelt_calls.append((url, kwargs))
        return _FakeResp(200, {"success": True, "textId": "tb_456"})

    sms_tb = SMSService(
        provider="textbelt",
        textbelt_api_key="textbelt",
        http_post=_fake_textbelt_post,
    )
    tb_res = sms_tb.send_sms("+916302348336", "Hello TextBelt")
    assert tb_res.status == "sent"
    assert tb_res.provider_sid == "tb_456"
    assert textbelt_calls[0][1]["data"]["phone"] == "+916302348336"

    # End-to-end NotificationService with Email + TextBelt
    tx_repo = LocalJSONRepository(store_dir=tmp_path / "tx")
    notif_repo = NotificationRepository(store_dir=tmp_path / "notif")
    _seed_sample_detections(tx_repo)
    svc = NotificationService(
        notif_repo=notif_repo,
        tx_repo=tx_repo,
        due_date_service=DueDateService(module4_base_url=""),
        sms_service=sms_tb,
        email_service=email_svc,
    )
    svc.save_preferences(
        svc.get_preferences().model_copy(
            update={
                "enabled": True,
                "mobile_number": "+916302348336",
                "email": "user@example.com",
                "sms_enabled": True,
                "whatsapp_enabled": False,
                "email_enabled": True,
            }
        )
    )
    test_email_rec = svc.send_test_notification("email")
    assert test_email_rec["status"] == "sent"
    assert test_email_rec["channel"] == "email"
    assert len(sent_emails) == 2
    test_email_body = sent_emails[-1].get_content()
    assert "Netflix" in test_email_body
    assert "Predicted next payment:" in test_email_body
    assert "Predicted amount: ₹299" in test_email_body
    assert "Frequency: monthly" in test_email_body
    assert "Confidence score: 92.0%" in test_email_body
    assert "Module 2 detected transaction history" in test_email_body

    check = svc.check_and_send_reminders(reference_date=date(2026, 12, 22))
    assert check["sent_count"] == 2
    email_record = next(record for record in check["records"] if record["channel"] == "email")
    assert email_record["merchant"] == "UPCOMING SUBSCRIPTIONS"
    assert "25 Dec 2026" in email_record["message_body"]
    assert "Predicted amount: ₹299" in email_record["message_body"]
    assert len(sent_emails) == 3

    duplicate_check = svc.check_and_send_reminders(reference_date=date(2026, 12, 22))
    assert duplicate_check["sent_count"] == 0
    assert duplicate_check["skipped_count"] == 2
    assert len(sent_emails) == 3
