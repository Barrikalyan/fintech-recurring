from fastapi.testclient import TestClient
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.main import app


def test_neon_connectivity(db_session: Session) -> None:
    result = db_session.execute(text("SELECT 1")).scalar_one()
    assert result == 1


def test_alembic_head_applied_and_tables_exist(test_engine: Engine) -> None:
    inspector = inspect(test_engine)
    tables = set(inspector.get_table_names())
    assert {
        "users",
        "transaction_uploads",
        "transactions",
        "refresh_tokens",
        "audit_logs",
        "optimization_settings",
        "subscription_preferences",
        "notification_preferences",
        "notification_logs",
        "alembic_version",
    } <= tables

    with test_engine.connect() as conn:
        version_num = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert version_num == "0005_notifications"


def test_health_endpoint(override_get_db: None) -> None:
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "connected"}
