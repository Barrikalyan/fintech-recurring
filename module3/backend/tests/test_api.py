import sys
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from main import app
import database.db as db_module
from database.models import Base


def test_health_and_api_info():
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/health").json()["status"] == "healthy"
        cors = client.options(
            "/api/summary",
            headers={
                "Origin": "http://localhost:5175",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert cors.status_code == 200
        assert cors.headers["access-control-allow-origin"] == "http://localhost:5175"


def test_analyze_returns_a_clear_error_when_analysis_fails(monkeypatch):
    import routes.alerts as alerts_route

    def fail_analysis(db):
        raise RuntimeError("internal database detail")

    monkeypatch.setattr(alerts_route, "run_full_analysis", fail_analysis)
    with TestClient(app) as client:
        response = client.post("/api/analyze")

    assert response.status_code == 500
    assert response.json()["detail"] == (
        "Transaction analysis failed. Check the backend logs for details."
    )
    assert "internal database detail" not in response.text


def test_csv_upload_analysis_alert_and_summary():
    db_module.Base.metadata.drop_all(bind=db_module.engine)
    db_module.Base.metadata.create_all(bind=db_module.engine)
    sample = (BACKEND_DIR.parent / "sample_data" / "transactions.csv").read_bytes()

    with TestClient(app) as client:
        upload = client.post(
            "/api/transactions/upload",
            files={"file": ("transactions.csv", sample, "text/csv")},
        )
        assert upload.status_code == 201
        upload_body = upload.json()
        assert upload_body["imported_count"] > 30
        assert upload_body["rejected_count"] == 0

        analysis = client.post("/api/analyze")
        assert analysis.status_code == 200
        analysis_body = analysis.json()
        assert analysis_body["price_increases_detected"] >= 2
        assert analysis_body["possible_duplicates_detected"] >= 1
        assert analysis_body["anomalies_detected"] >= 1

        alerts = client.get("/api/alerts").json()
        assert alerts
        required = {
            "alert_id", "merchant", "category", "current_amount",
            "transaction_date", "severity", "reason", "suggested_action",
        }
        assert required.issubset(alerts[0])

        summary = client.get("/api/summary").json()
        assert summary["summary"]["total_stored_transactions"] >= 30
        assert len(summary["monthly_trends"]) >= 3
        assert len(summary["merchant_spending"]) >= 5

        export = client.get("/api/reports/export?format=csv&report_type=alerts")
        assert export.status_code == 200
        assert "alert_id" in export.text


def test_api_validation_duplicate_import_clear_and_pdf():
    db_module.Base.metadata.drop_all(bind=db_module.engine)
    db_module.Base.metadata.create_all(bind=db_module.engine)

    with TestClient(app) as client:
        empty = client.post(
            "/api/transactions/upload",
            files={"file": ("empty.csv", b"", "text/csv")},
        )
        assert empty.status_code == 422

        wrong_columns = client.post(
            "/api/transactions/upload",
            files={"file": ("wrong.csv", b"name,value\nA,1\n", "text/csv")},
        )
        assert wrong_columns.status_code == 422

        sample = (BACKEND_DIR.parent / "sample_data" / "transactions.csv").read_bytes()
        first = client.post(
            "/api/transactions/upload",
            files={"file": ("transactions.csv", sample, "text/csv")},
        )
        assert first.status_code == 201

        second = client.post(
            "/api/transactions/upload",
            files={"file": ("transactions.csv", sample, "text/csv")},
        )
        assert second.status_code == 201
        assert second.json()["imported_count"] == 43
        assert second.json()["skipped_existing_count"] == 0
        assert second.json()["rejected_count"] == 0

        no_data = client.post("/api/analyze")
        assert no_data.status_code == 200

        pdf = client.get("/api/reports/export?format=pdf&report_type=alerts")
        assert pdf.status_code == 200
        assert pdf.headers["content-type"].startswith("application/pdf")

        cleared = client.delete("/api/transactions")
        assert cleared.status_code == 200
        assert cleared.json()["deleted_transactions"] == 43


def test_integration_csv_validation_rows_analysis_and_reimport():
    db_module.Base.metadata.drop_all(bind=db_module.engine)
    db_module.Base.metadata.create_all(bind=db_module.engine)
    csv_bytes = (
        b"transaction_id,merchant,amount,date\n"
        b"T001,Netflix,199,2026-01-01\n"
        b"T002,Spotify,119,2026-01-02\n"
        b"T003,YouTube,149,2026-01-03\n"
        b"T004,Netflix,299,2026-02-01\n"
        b"T005,Spotify,119,2026-02-02\n"
        b"T006,Unknown Merchant,5000,2026-02-03\n"
        b"T007,Spotify,119,2026-02-03\n"
        b"T008,Spotify,119,2026-02-03\n"
    )

    with TestClient(app) as client:
        upload = client.post(
            "/api/transactions/upload",
            files={"file": ("integration.csv", csv_bytes, "text/csv")},
        )
        assert upload.status_code == 201
        assert upload.json()["imported_count"] == 8
        assert upload.json()["rejected_count"] == 0

        transactions = client.get("/api/transactions").json()
        assert len(transactions) == 8

        analysis = client.post("/api/analyze").json()
        assert analysis["price_increases_detected"] >= 1
        assert analysis["possible_duplicates_detected"] >= 1
        assert analysis["anomalies_detected"] >= 1

        reupload = client.post(
            "/api/transactions/upload",
            files={"file": ("integration.csv", csv_bytes, "text/csv")},
        )
        assert reupload.status_code == 201
        assert reupload.json()["imported_count"] == 8
        assert reupload.json()["skipped_existing_count"] == 0
        assert len(client.get("/api/transactions").json()) == 8


def test_upload_replaces_previous_dataset_and_analysis():
    db_module.Base.metadata.drop_all(bind=db_module.engine)
    db_module.Base.metadata.create_all(bind=db_module.engine)
    initial_csv = (
        b"transaction_id,merchant,amount,date\n"
        b"OLD-001,Netflix,199,2026-01-01\n"
        b"OLD-002,Netflix,299,2026-02-01\n"
    )
    replacement_csv = (
        b"transaction_id,merchant,amount,date\n"
        b"NEW-001,Spotify,119,2026-03-01\n"
        b"NEW-002,Grocery Store,500,2026-03-02\n"
    )

    with TestClient(app) as client:
        first_upload = client.post(
            "/api/transactions/upload",
            files={"file": ("first.csv", initial_csv, "text/csv")},
        )
        assert first_upload.status_code == 201
        assert client.post("/api/analyze").status_code == 200
        assert client.get("/api/alerts").json()

        replacement = client.post(
            "/api/transactions/upload",
            files={"file": ("replacement.csv", replacement_csv, "text/csv")},
        )
        assert replacement.status_code == 201
        assert replacement.json()["imported_count"] == 2
        assert replacement.json()["skipped_existing_count"] == 0

        transactions = client.get("/api/transactions").json()
        assert {tx["transaction_id"] for tx in transactions} == {"NEW-001", "NEW-002"}
        assert client.get("/api/alerts").json() == []
        summary = client.get("/api/summary").json()["summary"]
        assert summary["total_stored_transactions"] == 2
        assert summary["total_transactions_analyzed"] == 0

        invalid_upload = client.post(
            "/api/transactions/upload",
            files={
                "file": (
                    "invalid.csv",
                    b"transaction_id,merchant,amount,date\nBAD-001,,100,2026-03-03\n",
                    "text/csv",
                )
            },
        )
        assert invalid_upload.status_code == 201
        assert invalid_upload.json()["imported_count"] == 0
        assert len(client.get("/api/transactions").json()) == 2


def test_csv_row_validation_cases():
    cases = [
        (
            b"transaction_id,merchant,amount,date\nBAD1,,100,2026-01-01\n",
            "Missing merchant",
        ),
        (
            b"transaction_id,merchant,amount,date\nBAD2,Netflix,text,2026-01-01\n",
            "Invalid amount",
        ),
        (
            b"transaction_id,merchant,amount,date\nBAD3,Netflix,-199,2026-01-01\n",
            "Negative amount",
        ),
        (
            b"transaction_id,merchant,amount,date\nBAD4,Netflix,199,not-a-date\n",
            "Invalid date",
        ),
    ]
    with TestClient(app) as client:
        for content, label in cases:
            response = client.post(
                "/api/transactions/upload",
                files={"file": (f"{label.replace(' ', '_')}.csv", content, "text/csv")},
            )
            assert response.status_code == 201, label
            body = response.json()
            assert body["imported_count"] == 0, label
            assert body["rejected_count"] == 1, label


def test_wrong_file_type_and_large_file_limits():
    with TestClient(app) as client:
        wrong = client.post(
            "/api/transactions/upload",
            files={"file": ("payments.txt", b"not csv", "text/plain")},
        )
        assert wrong.status_code == 400

        oversized = client.post(
            "/api/transactions/upload",
            files={"file": ("large.csv", b"x" * (10 * 1024 * 1024 + 1), "text/csv")},
        )
        assert oversized.status_code == 413
