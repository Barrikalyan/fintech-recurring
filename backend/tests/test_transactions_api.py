from decimal import Decimal
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.main import app
from app.models import AuditLog, Transaction, TransactionUpload


def _register_and_login(client: TestClient, email: str, name: str = "User") -> tuple[str, dict[str, str]]:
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
    token = login.json()["access_token"]
    return reg.json()["id"], {"Authorization": f"Bearer {token}"}


def test_upload_happy_path_duplicate_file_overlap_and_identical_rows(
    override_get_db: None,
    db_session: Session,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    client = TestClient(app)
    user_id, headers = _register_and_login(client, "uploader@example.com")

    csv_1 = (
        "transaction_date,transaction_description,transaction_amount,transaction_type,transaction_reference,currency\n"
        "2026-12-01,SALARY CREDIT,85000.00,credit,SAL-001,INR\n"
        "2026-12-05,NETFLIX.COM*MUM,199.00,debit,,INR\n"
        "2026-12-06,BLUE TOKAI COFFEE,280.00,debit,,INR\n"
        "2026-12-06,BLUE TOKAI COFFEE,280.00,debit,,INR\n"
        "31-02-2026,BAD ROW SECRET DESC,100.00,debit,,INR\n"
    ).encode("utf-8")

    res1 = client.post(
        "/transactions/upload",
        headers=headers,
        data={"consent": "true"},
        files={"file": ("../../evil/path/stmt1.csv", csv_1, "text/csv")},
    )
    assert res1.status_code == 201
    body1 = res1.json()
    assert body1["duplicate_file"] is False
    assert body1["total_rows"] == 5
    assert body1["imported_rows"] == 4
    assert body1["duplicate_rows"] == 0
    assert body1["rejected_rows"] == 1
    assert body1["original_filename"] == "stmt1.csv"
    assert "BAD ROW SECRET DESC" not in str(body1["rejected_details"])

    # Path traversal did not escape tmp_path / user_id
    upload_row = db_session.scalar(
        select(TransactionUpload).where(TransactionUpload.id == uuid.UUID(body1["upload_id"]))
    )
    assert upload_row is not None
    assert upload_row.storage_key is not None
    assert upload_row.storage_key.startswith(f"{user_id}/")
    assert ".." not in upload_row.storage_key

    # Re-uploading exact same file -> 200 duplicate_file=True, 0 new rows
    res2 = client.post(
        "/transactions/upload",
        headers=headers,
        data={"consent": "true"},
        files={"file": ("stmt1_copy.csv", csv_1, "text/csv")},
    )
    assert res2.status_code == 200
    assert res2.json()["duplicate_file"] is True
    assert res2.json()["upload_id"] == body1["upload_id"]

    # Overlapping different file: shares SAL-001 (even with slightly varied narration) + NETFLIX + 1 new Spotify row
    csv_2 = (
        "transaction_date,transaction_description,transaction_amount,transaction_type,transaction_reference,currency\n"
        "2026-12-01,NEFT SALARY PAYROLL CREDIT,85000.00,credit,SAL-001,INR\n"
        "2026-12-05,NETFLIX.COM*MUM,199.00,debit,,INR\n"
        "2026-12-07,ACH D- SPOTIFY INDIA-1234567,119.00,debit,ACH-01,INR\n"
    ).encode("utf-8")
    res3 = client.post(
        "/transactions/upload",
        headers=headers,
        data={"consent": "true"},
        files={"file": ("stmt2.csv", csv_2, "text/csv")},
    )
    assert res3.status_code == 201
    body3 = res3.json()
    assert body3["imported_rows"] == 1
    assert body3["duplicate_rows"] == 2

    # Combined chronological view (oldest -> newest) across both slips without duplicates
    combined_asc = client.get("/transactions?sort_by=date&sort_order=asc", headers=headers)
    assert combined_asc.status_code == 200
    items_asc = combined_asc.json()["items"]
    assert len(items_asc) == 5
    dates_asc = [item["transaction_date"] for item in items_asc]
    assert dates_asc == sorted(dates_asc)

    # Single-slip view and per-slip summary vs combined summary
    single_slip = client.get(f"/transactions?upload_id={body3['upload_id']}", headers=headers)
    assert single_slip.status_code == 200
    assert single_slip.json()["total"] == 1
    assert single_slip.json()["items"][0]["merchant_name"] == "Spotify"

    slip2_summary = client.get(f"/transactions/summary?upload_id={body3['upload_id']}", headers=headers)
    assert slip2_summary.status_code == 200
    assert slip2_summary.json()["total_transactions"] == 1
    assert slip2_summary.json()["total_debit"] == "119.00"
    assert slip2_summary.json()["total_credit"] == "0.00"

    combined_summary = client.get("/transactions/summary", headers=headers)
    assert combined_summary.status_code == 200
    assert combined_summary.json()["total_transactions"] == 5
    assert combined_summary.json()["total_debit"] == "878.00"  # 199 + 280 + 280 + 119 (no duplicate SAL/Netflix)
    assert combined_summary.json()["total_credit"] == "85000.00"

    # Audit entries written
    consent_audits = db_session.scalars(
        select(AuditLog).where(AuditLog.action == "STATEMENT_CONSENT")
    ).all()
    upload_audits = db_session.scalars(
        select(AuditLog).where(AuditLog.action == "STATEMENT_UPLOAD")
    ).all()
    assert len(consent_audits) >= 2
    assert len(upload_audits) == 2


def test_upload_validation_security_guards(
    override_get_db: None,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    client = TestClient(app)

    # Unauthenticated -> 401
    unauth = client.post(
        "/transactions/upload",
        data={"consent": "true"},
        files={"file": ("a.csv", b"date,description,amount,type\n", "text/csv")},
    )
    assert unauth.status_code == 401

    _, headers = _register_and_login(client, "guards@example.com")

    # Missing/false consent -> 400
    no_consent = client.post(
        "/transactions/upload",
        headers=headers,
        data={"consent": "false"},
        files={"file": ("a.csv", b"date,description,amount,type\n", "text/csv")},
    )
    assert no_consent.status_code == 400
    assert no_consent.json()["code"] == "CONSENT_REQUIRED"

    # Wrong extension & .xlsm -> 422
    for bad_name in ("malware.exe", "macros.xlsm"):
        bad_ext = client.post(
            "/transactions/upload",
            headers=headers,
            data={"consent": "true"},
            files={"file": (bad_name, b"dummy", "application/octet-stream")},
        )
        assert bad_ext.status_code == 422

    # Corrupt xlsx (not a zip) -> 422
    corrupt_xlsx = client.post(
        "/transactions/upload",
        headers=headers,
        data={"consent": "true"},
        files={"file": ("bad.xlsx", b"not-a-zip-file", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert corrupt_xlsx.status_code == 422

    # Oversize file -> 413
    monkeypatch.setattr(settings, "max_upload_mb", 0)
    oversize = client.post(
        "/transactions/upload",
        headers=headers,
        data={"consent": "true"},
        files={"file": ("big.csv", b"date,description,amount,type\n2026-12-01,X,10.00,dr\n", "text/csv")},
    )
    assert oversize.status_code == 413
    assert oversize.json()["code"] == "FILE_TOO_LARGE"


def test_user_isolation_summary_pagination_filters_and_deletes(
    override_get_db: None,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    client = TestClient(app)

    _, headers_a = _register_and_login(client, "usera@example.com", "User A")
    _, headers_b = _register_and_login(client, "userb@example.com", "User B")

    csv_a = (
        "transaction_date,transaction_description,transaction_amount,transaction_type,transaction_reference,currency\n"
        "2026-11-01,SALARY,1000.00,credit,REF1,INR\n"
        "2026-11-05,NETFLIX.COM*MUM,199.10,debit,REF2,INR\n"
        "2026-12-05,NETFLIX.COM*MUM,299.25,debit,REF3,INR\n"
        "2026-12-07,SPOTIFY INDIA,119.00,debit,REF4,INR\n"
    ).encode("utf-8")

    up_a = client.post(
        "/transactions/upload",
        headers=headers_a,
        data={"consent": "true"},
        files={"file": ("a.csv", csv_a, "text/csv")},
    )
    assert up_a.status_code == 201
    upload_id_a = up_a.json()["upload_id"]

    # Pagination & filters for User A
    list_a = client.get("/transactions?limit=2&offset=0&merchant=Netflix", headers=headers_a)
    assert list_a.status_code == 200
    assert list_a.json()["total"] == 2
    assert len(list_a.json()["items"]) == 2
    tx_id_a = list_a.json()["items"][0]["id"]

    # Exact Decimal summary for User A
    sum_a = client.get("/transactions/summary", headers=headers_a)
    assert sum_a.status_code == 200
    s = sum_a.json()
    assert s["total_transactions"] == 4
    assert s["total_credit"] == "1000.00"
    assert s["total_debit"] == "617.35"
    assert s["net"] == "382.65"
    assert Decimal(s["total_debit"]) == Decimal("617.35")
    assert s["top_merchants"][0]["merchant"] == "Netflix"
    assert s["top_merchants"][0]["total_debit"] == "498.35"

    # Isolation: User B cannot read, list, summarize, or delete User A's data (404s / empty)
    assert client.get("/transactions", headers=headers_b).json()["total"] == 0
    assert client.get("/transactions/summary", headers=headers_b).json()["total_transactions"] == 0
    assert client.get("/transactions/uploads", headers=headers_b).json() == []
    assert client.get(f"/transactions/{tx_id_a}", headers=headers_b).status_code == 404
    assert client.delete(f"/transactions/{tx_id_a}", headers=headers_b).status_code == 404
    assert client.delete(f"/transactions/uploads/{upload_id_a}", headers=headers_b).status_code == 404

    # User A deletes one transaction -> 204, then 404
    assert client.delete(f"/transactions/{tx_id_a}", headers=headers_a).status_code == 204
    assert client.get(f"/transactions/{tx_id_a}", headers=headers_a).status_code == 404

    # User A deletes upload -> 204, transactions cascade-deleted
    assert client.delete(f"/transactions/uploads/{upload_id_a}", headers=headers_a).status_code == 204
    assert client.get("/transactions", headers=headers_a).json()["total"] == 0
