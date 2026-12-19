from __future__ import annotations

import importlib

settings_module = importlib.import_module("config.settings")


def test_local_dotenv_fills_empty_twilio_environment_without_overriding_values(
    tmp_path, monkeypatch
):
    (tmp_path / ".env").write_text(
        "TWILIO_ACCOUNT_SID=AC_FROM_FILE\n"
        "TWILIO_AUTH_TOKEN=TOKEN_FROM_FILE\n"
        "TWILIO_PHONE_NUMBER=+15005550006\n"
        "TWILIO_WHATSAPP_NUMBER=whatsapp:+14155238886\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(settings_module, "BASE_DIR", tmp_path)
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC_FROM_ENV")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "")
    monkeypatch.setenv("TWILIO_PHONE_NUMBER", "   ")
    monkeypatch.delenv("TWILIO_WHATSAPP_NUMBER", raising=False)

    settings_module._load_local_environment()

    assert settings_module.settings.twilio_account_sid == "AC_FROM_ENV"
    assert settings_module.settings.twilio_auth_token == "TOKEN_FROM_FILE"
    assert settings_module.settings.twilio_phone_number == "+15005550006"
    assert settings_module.settings.twilio_whatsapp_number == "whatsapp:+14155238886"
