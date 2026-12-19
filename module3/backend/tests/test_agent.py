import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from agent.schemas import InvestigationNarrative
from agent.service import run_investigation
from agent.tools import search_provider_pricing
from database.db import Base, get_db
from database.models import AlertRecord, InvestigationRecord, TransactionRecord


@pytest.fixture
def db_session(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_SHARE_TRANSACTION_DATA", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def add_transaction(db, transaction_id, merchant, amount, date_value, currency="INR"):
    record = TransactionRecord(
        transaction_id=transaction_id,
        merchant=merchant,
        raw_merchant=merchant,
        amount=amount,
        currency=currency,
        date=date_value,
        status="Normal",
    )
    db.add(record)
    db.flush()
    return record


def add_alert(db, alert_id, category, merchant, ids, previous=None, current=0, when="2026-03-01"):
    record = AlertRecord(
        alert_id=alert_id,
        run_id="RUN-TEST",
        merchant=merchant,
        category=category,
        previous_amount=previous,
        current_amount=current,
        increase_amount=(current - previous) if previous is not None else None,
        percentage_change=((current - previous) / previous * 100) if previous else None,
        transaction_date=when,
        severity="Medium",
        reason="Existing detector alert",
        suggested_action="Review the charge.",
        related_transaction_ids=json.dumps(ids),
        metadata_json=json.dumps({"currency": "INR"}),
    )
    db.add(record)
    db.commit()
    return record


def test_price_investigation_compares_history_and_marks_mandate_unavailable(db_session):
    add_transaction(db_session, "N1", "Netflix", 199, "2026-01-01")
    add_transaction(db_session, "N2", "Netflix", 199, "2026-02-01")
    add_transaction(db_session, "N3", "Netflix", 299, "2026-03-01")
    add_alert(db_session, "ALT-P1", "Price Increase", "Netflix", ["N2", "N3"], 199, 299)

    report = run_investigation(db_session, "ALT-P1", "price_increase")

    assert report.investigation_status == "completed"
    assert report.historical_comparison["absolute_increase"] == 100
    assert report.historical_comparison["percentage_increase"] == 50.25
    assert report.historical_comparison["median_billing_interval_days"] == 29.5
    assert report.mandate_findings["available"] is False
    assert report.historical_comparison["mandate_limit_status"] == "unavailable"
    assert db_session.query(InvestigationRecord).count() == 1
    audit = json.loads(db_session.query(InvestigationRecord).one().audit_json)
    assert audit["events"][-1] == "persisted_investigation_report"
    assert audit["evidence_counts"]["transactions"] == len(report.evidence)


def test_duplicate_investigation_never_confirms_debit_from_similarity_alone(db_session):
    add_transaction(db_session, "S1", "Spotify", 119, "2026-06-02")
    add_transaction(db_session, "S2", "Spotify", 119, "2026-06-02")
    add_alert(db_session, "ALT-D1", "Possible Duplicate", "Spotify", ["S1", "S2"], current=119)

    report = run_investigation(db_session, "ALT-D1", "duplicate")

    assert report.historical_comparison["assessment"] == "identical_record_fields"
    assert report.historical_comparison["duplicate_likelihood"] is None
    assert "does not confirm" in report.possible_explanation
    assert {item["transaction_id"] for item in report.evidence} == {"S1", "S2"}


def test_anomaly_investigation_explains_historical_difference_without_fraud_claim(db_session):
    add_transaction(db_session, "A1", "Cloud Service", 2000, "2026-01-01")
    add_transaction(db_session, "A2", "Cloud Service", 2100, "2026-02-01")
    add_transaction(db_session, "A3", "Cloud Service", 1900, "2026-03-01")
    add_transaction(db_session, "A4", "Cloud Service", 15000, "2026-04-01")
    add_alert(db_session, "ALT-A1", "Potential Anomaly", "Cloud Service", ["A4"], current=15000)

    report = run_investigation(db_session, "ALT-A1", "anomaly")

    assert report.investigation_status == "completed"
    assert report.historical_comparison["median_previous_amount"] == 2000
    assert report.historical_comparison["ratio_to_previous_median"] == 7.5
    assert "not confirmed fraud" in report.possible_explanation


def test_price_investigation_handles_missing_history_and_mandate(db_session):
    add_transaction(db_session, "ONLY", "Netflix", 299, "2026-03-01")
    add_alert(db_session, "ALT-P2", "Price Increase", "Netflix", ["MISSING", "ONLY"], 199, 299)

    report = run_investigation(db_session, "ALT-P2", "price_increase")

    assert report.investigation_status == "insufficient_evidence"
    assert report.historical_comparison["comparison_currency_matches"] is False
    assert report.historical_comparison["absolute_increase"] is None
    assert report.mandate_findings["available"] is False
    assert any("mandate" in item.lower() for item in report.missing_information)


def test_price_investigation_does_not_compare_different_currencies(db_session):
    add_transaction(db_session, "USD1", "Netflix", 199, "2026-01-01", "USD")
    add_transaction(db_session, "INR1", "Netflix", 299, "2026-02-01", "INR")
    add_alert(db_session, "ALT-CURRENCY", "Price Increase", "Netflix", ["USD1", "INR1"], 199, 299)

    report = run_investigation(db_session, "ALT-CURRENCY", "price_increase")

    assert report.investigation_status == "insufficient_evidence"
    assert report.historical_comparison["comparison_currency_matches"] is False
    assert report.historical_comparison["absolute_increase"] is None


def test_duplicate_investigation_marks_currency_mismatch_as_unsupported(db_session):
    add_transaction(db_session, "USD2", "Spotify", 119, "2026-06-02", "USD")
    add_transaction(db_session, "INR2", "Spotify", 119, "2026-06-02", "INR")
    add_alert(db_session, "ALT-D-CURRENCY", "Possible Duplicate", "Spotify", ["USD2", "INR2"], current=119)

    report = run_investigation(db_session, "ALT-D-CURRENCY", "duplicate")

    assert report.historical_comparison["currencies_match"] is False
    assert report.historical_comparison["assessment"] == "similar_or_insufficient_evidence"


def test_tavily_unavailable_does_not_block_price_investigation(db_session):
    add_transaction(db_session, "P1", "Netflix", 199, "2026-01-01")
    add_transaction(db_session, "P2", "Netflix", 299, "2026-02-01")
    add_alert(db_session, "ALT-P3", "Price Increase", "Netflix", ["P1", "P2"], 199, 299)

    report = run_investigation(db_session, "ALT-P3", "price_increase")

    assert report.investigation_status == "completed"
    assert report.external_research == []
    assert any("Tavily" in item for item in report.missing_information)


def test_tavily_timeout_does_not_block_price_investigation(db_session, monkeypatch):
    add_transaction(db_session, "T1", "Netflix", 199, "2026-01-01")
    add_transaction(db_session, "T2", "Netflix", 299, "2026-02-01")
    add_alert(db_session, "ALT-TIMEOUT", "Price Increase", "Netflix", ["T1", "T2"], 199, 299)
    monkeypatch.setenv("TAVILY_API_KEY", "test-key")
    monkeypatch.setattr(
        "agent.nodes.search_provider_pricing",
        lambda merchant, currency: (_ for _ in ()).throw(TimeoutError()),
    )

    report = run_investigation(db_session, "ALT-TIMEOUT", "price_increase")

    assert report.investigation_status == "completed"
    assert report.external_research == []
    assert any("Tavily research was unavailable" in item for item in report.missing_information)


def test_gemini_unavailable_returns_marked_evidence_only_report(db_session):
    add_transaction(db_session, "G1", "Netflix", 199, "2026-01-01")
    add_transaction(db_session, "G2", "Netflix", 299, "2026-02-01")
    add_alert(db_session, "ALT-G1", "Price Increase", "Netflix", ["G1", "G2"], 199, 299)

    report = run_investigation(db_session, "ALT-G1", "price_increase")

    assert report.explanation_mode == "evidence_only"
    assert any("Gemini" in item for item in report.missing_information)
    assert "Evidence-only summary" in report.investigation_summary


def test_gemini_provider_failure_uses_explicit_fallback(db_session, monkeypatch):
    add_transaction(db_session, "GF1", "Netflix", 199, "2026-01-01")
    add_transaction(db_session, "GF2", "Netflix", 299, "2026-02-01")
    add_alert(db_session, "ALT-GEMINI-FAIL", "Price Increase", "Netflix", ["GF1", "GF2"], 199, 299)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(
        "agent.nodes._build_gemini_model",
        lambda: (_ for _ in ()).throw(TimeoutError()),
    )

    report = run_investigation(db_session, "ALT-GEMINI-FAIL", "price_increase")

    assert report.explanation_mode == "evidence_only"
    assert any("Gemini was unavailable" in item for item in report.missing_information)


def test_insufficient_anomaly_history_is_reported(db_session):
    add_transaction(db_session, "A5", "New Merchant", 15000, "2026-04-01")
    add_alert(db_session, "ALT-A2", "Potential Anomaly", "New Merchant", ["A5"], current=15000)

    report = run_investigation(db_session, "ALT-A2", "anomaly")

    assert report.investigation_status == "insufficient_evidence"
    assert report.historical_comparison["median_previous_amount"] is None
    assert any("earlier" in item for item in report.missing_information)


def test_tavily_filters_unrelated_public_results(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "test-key")
    monkeypatch.setattr(
        "agent.tools._invoke_tavily",
        lambda query: {
            "results": [{
                "title": "Unrelated streaming service",
                "url": "https://example.org/pricing",
                "content": "Plans and prices for another provider.",
            }]
        },
    )

    assert search_provider_pricing("Netflix", "INR") == []


def test_tavily_never_searches_arbitrary_merchant_names(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "test-key")
    monkeypatch.setattr(
        "agent.tools._invoke_tavily",
        lambda query: pytest.fail("Private merchant names must not be sent to Tavily."),
    )

    assert search_provider_pricing("Private Individual", "INR") == []


def test_tavily_uses_only_public_provider_query_and_marks_official_source(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "test-key")
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "results": [{
                    "title": "Netflix plans and pricing",
                    "url": "https://www.netflix.com/in/",
                    "content": "Current public plan information.",
                }]
            }

    def fake_post(url, json, timeout):
        captured.update(json)
        assert timeout.connect == 3.0
        return FakeResponse()

    monkeypatch.setattr("agent.tools.httpx.post", fake_post)
    results = search_provider_pricing("Netflix", "INR")

    assert results[0]["official"] is True
    assert captured["api_key"] == "test-key"
    assert "Netflix" in captured["query"]
    assert "India" in captured["query"]
    assert captured["max_results"] == 5


def test_gemini_receives_only_non_identifying_evidence_and_structures_output(
    db_session,
    monkeypatch,
):
    add_transaction(db_session, "PRIVATE-ID", "Private Merchant", 287.25, "2026-01-01")
    add_transaction(db_session, "PRIVATE-ID-2", "Private Merchant", 399.75, "2026-02-01")
    add_alert(
        db_session,
        "ALT-G2",
        "Price Increase",
        "Private Merchant",
        ["PRIVATE-ID", "PRIVATE-ID-2"],
        287.25,
        399.75,
    )
    captured = []

    class FakeModel:
        def invoke(self, messages):
            captured.extend(messages)
            return InvestigationNarrative(
                investigation_summary="History was compared.",
                possible_explanation="The record does not establish a cause.",
                recommended_actions=["Check the provider billing page."],
            )

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr("agent.nodes._build_gemini_model", lambda: FakeModel())

    report = run_investigation(db_session, "ALT-G2", "price_increase")
    prompt = str(captured)

    assert report.explanation_mode == "gemini"
    assert "PRIVATE-ID" not in prompt
    assert "Private Merchant" not in prompt
    assert "287.25" not in prompt

    captured.clear()
    monkeypatch.setenv("GEMINI_SHARE_TRANSACTION_DATA", "true")
    run_investigation(db_session, "ALT-G2", "price_increase")
    opted_in_prompt = str(captured)
    assert "PRIVATE-ID" not in opted_in_prompt
    assert "Private Merchant" in opted_in_prompt
    assert "287.25" in opted_in_prompt
    assert "payment_method" not in opted_in_prompt


def test_api_creates_and_retrieves_investigation_without_changing_detection(
    db_session,
    monkeypatch,
):
    import main

    add_transaction(db_session, "API1", "Spotify", 119, "2026-06-01")
    add_transaction(db_session, "API2", "Spotify", 119, "2026-06-01")
    alert = add_alert(db_session, "ALT-API", "Possible Duplicate", "Spotify", ["API1", "API2"], current=119)
    original_reason = alert.reason

    def override_db():
        yield db_session

    main.app.dependency_overrides[get_db] = override_db
    monkeypatch.setattr(main, "init_db", lambda: None)
    try:
        with TestClient(main.app) as client:
            response = client.post(
                "/api/agent/investigate",
                json={"detection_id": "ALT-API", "detection_type": "duplicate"},
            )
            assert response.status_code == 201
            body = response.json()
            retrieved = client.get(f"/api/agent/investigations/{body['investigation_id']}")
            assert retrieved.status_code == 200
            assert retrieved.json()["investigation_id"] == body["investigation_id"]
            mismatch = client.post(
                "/api/agent/investigate",
                json={"detection_id": "ALT-API", "detection_type": "anomaly"},
            )
            assert mismatch.status_code == 422
            assert db_session.query(AlertRecord).filter_by(alert_id="ALT-API").one().reason == original_reason
            cleared = client.delete("/api/transactions")
            assert cleared.status_code == 200
            assert cleared.json()["deleted_investigations"] == 1
    finally:
        main.app.dependency_overrides.pop(get_db, None)
