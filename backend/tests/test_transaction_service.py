from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models import Transaction, TransactionUpload, User
from app.services.transaction_service import (
    get_transaction_for_user,
    get_user_transactions,
)


def test_get_transaction_for_user_isolates_users(db_session: Session) -> None:
    owner = User(name="Owner", email="owner@example.com", password_hash="h1")
    other = User(name="Other", email="other@example.com", password_hash="h2")
    db_session.add_all([owner, other])
    db_session.flush()

    upload = TransactionUpload(user_id=owner.id, status="COMPLETED")
    db_session.add(upload)
    db_session.flush()

    tx = Transaction(
        user_id=owner.id,
        upload_id=upload.id,
        transaction_date=date(2026, 12, 5),
        description="NETFLIX SUBSCRIPTION",
        merchant_name="Netflix",
        amount=Decimal("199.00"),
        transaction_type="DEBIT",
        fingerprint="e" * 64,
    )
    db_session.add(tx)
    db_session.commit()

    assert get_transaction_for_user(db_session, owner.id, tx.id) is not None
    assert get_transaction_for_user(db_session, other.id, tx.id) is None


def test_get_user_transactions_filters_and_orders(db_session: Session) -> None:
    user = User(name="Reader", email="reader@example.com", password_hash="h")
    db_session.add(user)
    db_session.flush()

    upload = TransactionUpload(user_id=user.id, status="COMPLETED")
    db_session.add(upload)
    db_session.flush()

    tx_late = Transaction(
        user_id=user.id,
        upload_id=upload.id,
        transaction_date=date(2026, 12, 10),
        description="SPOTIFY",
        merchant_name="Spotify",
        amount=Decimal("119.00"),
        transaction_type="DEBIT",
        fingerprint="f" * 64,
    )
    tx_early = Transaction(
        user_id=user.id,
        upload_id=upload.id,
        transaction_date=date(2026, 11, 5),
        description="NETFLIX",
        merchant_name="Netflix",
        amount=Decimal("199.00"),
        transaction_type="DEBIT",
        fingerprint="1" * 64,
    )
    tx_credit = Transaction(
        user_id=user.id,
        upload_id=upload.id,
        transaction_date=date(2026, 12, 1),
        description="REFUND",
        merchant_name="Netflix",
        amount=Decimal("50.00"),
        transaction_type="CREDIT",
        fingerprint="2" * 64,
    )
    db_session.add_all([tx_late, tx_early, tx_credit])
    db_session.commit()

    all_rows = get_user_transactions(db_session, user.id)
    assert [r.id for r in all_rows] == [tx_early.id, tx_credit.id, tx_late.id]

    filtered = get_user_transactions(
        db_session,
        user.id,
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        transaction_type="DEBIT",
        merchant_name="Spotify",
    )
    assert [r.id for r in filtered] == [tx_late.id]
