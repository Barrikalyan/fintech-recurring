from collections.abc import Generator
from pathlib import Path
import sys

from alembic import command
from alembic.config import Config as AlembicConfig
import pytest
from sqlalchemy import Engine, create_engine, pool
from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import normalize_neon_url, settings  # noqa: E402
from app.core.rate_limit import rate_limiter  # noqa: E402
from app.database import get_db  # noqa: E402
from app.main import app  # noqa: E402


def _assert_safe_test_database() -> str:
    """Refuse to run tests unless DATABASE_URL_TEST is set and isolated from main/direct URLs."""
    raw_test = settings.database_url_test.strip()
    if not raw_test:
        pytest.exit(
            "REFUSED: DATABASE_URL_TEST is unset. Tests must run against a dedicated Neon test branch.",
            returncode=2,
        )

    normalized_test = normalize_neon_url(raw_test)

    for label, other_raw in (
        ("DATABASE_URL", settings.database_url.strip()),
        ("DATABASE_URL_DIRECT", settings.database_url_direct.strip()),
    ):
        if not other_raw:
            continue
        if raw_test == other_raw or normalized_test == normalize_neon_url(other_raw):
            pytest.exit(
                f"REFUSED: DATABASE_URL_TEST matches {label}. Tests must never touch the main database.",
                returncode=2,
            )

    return normalized_test


def pytest_configure(config: pytest.Config) -> None:
    """Fail fast before test collection/execution if test DB isolation is violated."""
    _assert_safe_test_database()


@pytest.fixture(scope="session")
def test_database_url() -> str:
    return _assert_safe_test_database()


@pytest.fixture(scope="session")
def test_engine(test_database_url: str) -> Generator[Engine, None, None]:
    engine = create_engine(test_database_url, poolclass=pool.NullPool)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def migrated_test_db(test_database_url: str) -> None:
    """Run Alembic upgrade to head on the isolated test Neon branch."""
    alembic_cfg = AlembicConfig(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    alembic_cfg.attributes["database_url"] = test_database_url
    command.upgrade(alembic_cfg, "head")


@pytest.fixture()
def db_session(test_engine: Engine) -> Generator[Session, None, None]:
    """Provide an isolated transactional session using savepoints."""
    connection = test_engine.connect()
    outer_tx = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer_tx.rollback()
        connection.close()


@pytest.fixture(autouse=True)
def reset_rate_limiter() -> Generator[None, None, None]:
    rate_limiter.reset()
    yield
    rate_limiter.reset()


@pytest.fixture()
def override_get_db(db_session: Session) -> Generator[None, None, None]:
    """Override FastAPI get_db dependency to use the isolated test session."""

    def _get_test_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _get_test_db
    try:
        yield
    finally:
        app.dependency_overrides.clear()
