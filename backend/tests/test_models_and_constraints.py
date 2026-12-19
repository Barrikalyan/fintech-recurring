from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Base, RefreshToken, Transaction, TransactionUpload, User
from app.schemas import TransactionRead


def test_model_imports_registered_on_base() -> None:
    assert set(Base.metadata.tables.keys()) == {
        "users",
        "transaction_uploads",
        "transactions",
        "refresh_tokens",
        "audit_logs",
        "optimization_settings",
        "subscription_preferences",
        "notification_preferences",
        "notification_logs",
    }


def test_user_creation_and_safe_repr(db_session: Session) -> None:
    user = User(
        name="Alice",
        email="Alice.Tester@Example.COM",
        password_hash="not-a-real-hash",
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    assert user.id is not None
    assert user.email == "alice.tester@example.com"
    assert user.is_active is True
    assert "not-a-real-hash" not in repr(user)


def test_duplicate_email_case_insensitive_rejected(db_session: Session) -> None:
    u1 = User(name="One", email="dup@example.com", password_hash="h1")
    db_session.add(u1)
    db_session.commit()

    u2 = User(name="Two", email="DUP@Example.Com", password_hash="h2")
    db_session.add(u2)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_foreign_keys_enforced(db_session: Session) -> None:
    orphan_upload = TransactionUpload(
        user_id=uuid.uuid4(),
        original_filename="missing.csv",
        status="PENDING",
    )
    db_session.add(orphan_upload)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_cascade_delete_user_removes_children(db_session: Session) -> None:
    user = User(name="Cascade", email="cascade@example.com", password_hash="h")
    db_session.add(user)
    db_session.flush()

    upload = TransactionUpload(user_id=user.id, original_filename="stmt.csv", status="COMPLETED")
    db_session.add(upload)
    db_session.flush()

    tx = Transaction(
        user_id=user.id,
        upload_id=upload.id,
        transaction_date=date(2026, 12, 5),
        description="NETFLIX SUBSCRIPTION",
        merchant_name="Netflix",
        amount=Decimal("199.00"),
        transaction_type="DEBIT",
        fingerprint="a" * 64,
    )
    token = RefreshToken(
        user_id=user.id,
        token_hash="b" * 64,
        expires_at=datetime.now(timezone.utc) + timedelta(days=7),
    )
    db_session.add_all([tx, token])
    db_session.commit()

    tx_id, upload_id, token_id = tx.id, upload.id, token.id
    db_session.delete(user)
    db_session.commit()

    assert db_session.scalar(select(TransactionUpload).where(TransactionUpload.id == upload_id)) is None
    assert db_session.scalar(select(Transaction).where(Transaction.id == tx_id)) is None
    assert db_session.scalar(select(RefreshToken).where(RefreshToken.id == token_id)) is None


def test_transaction_decimal_precision_and_contract(db_session: Session) -> None:
    user = User(name="Precision", email="precision@example.com", password_hash="h")
    db_session.add(user)
    db_session.flush()

    upload = TransactionUpload(user_id=user.id, original_filename="p.csv", status="COMPLETED")
    db_session.add(upload)
    db_session.flush()

    tx = Transaction(
        user_id=user.id,
        upload_id=upload.id,
        transaction_date=date(2026, 12, 5),
        description="NETFLIX SUBSCRIPTION",
        merchant_name="Netflix",
        amount=Decimal("199.00"),
        transaction_type="DEBIT",
        fingerprint="c" * 64,
    )
    db_session.add(tx)
    db_session.commit()
    db_session.expire_all()

    loaded = db_session.scalar(select(Transaction).where(Transaction.id == tx.id))
    assert loaded is not None
    assert isinstance(loaded.amount, Decimal)
    assert loaded.amount == Decimal("199.00")
    assert "NETFLIX SUBSCRIPTION" not in repr(loaded)

    contract = TransactionRead.model_validate(loaded).model_dump(mode="json")
    assert contract["amount"] == "199.00"
    assert isinstance(contract["amount"], str)


@pytest.mark.parametrize("bad_amount", [Decimal("0.00"), Decimal("-10.00")])
def test_check_constraint_rejects_non_positive_amount(db_session: Session, bad_amount: Decimal) -> None:
    user = User(name="AmtCheck", email=f"amt_{bad_amount}@example.com", password_hash="h")
    db_session.add(user)
    db_session.flush()

    upload = TransactionUpload(user_id=user.id, status="PENDING")
    db_session.add(upload)
    db_session.flush()

    tx = Transaction(
        user_id=user.id,
        upload_id=upload.id,
        transaction_date=date(2026, 12, 5),
        description="BAD AMOUNT",
        amount=bad_amount,
        transaction_type="DEBIT",
        fingerprint=uuid.uuid4().hex + "0" * 32,
    )
    db_session.add(tx)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_check_constraint_rejects_invalid_transaction_type(db_session: Session) -> None:
    user = User(name="TypeCheck", email="typecheck@example.com", password_hash="h")
    db_session.add(user)
    db_session.flush()

    upload = TransactionUpload(user_id=user.id, status="PENDING")
    db_session.add(upload)
    db_session.flush()

    tx = Transaction(
        user_id=user.id,
        upload_id=upload.id,
        transaction_date=date(2026, 12, 5),
        description="INVALID TYPE",
        amount=Decimal("50.00"),
        transaction_type="TRANSFER",
        fingerprint="d" * 64,
    )
    db_session.add(tx)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_check_constraint_rejects_invalid_upload_status(db_session: Session) -> None:
    user = User(name="StatusCheck", email="statuscheck@example.com", password_hash="h")
    db_session.add(user)
    db_session.flush()

    upload = TransactionUpload(user_id=user.id, status="UNKNOWN")
    db_session.add(upload)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
