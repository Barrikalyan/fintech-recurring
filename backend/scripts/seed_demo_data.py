"""Idempotent development seed script for the Smart Fintech Agent database."""

from datetime import date
from decimal import Decimal
import hashlib
from pathlib import Path
import sys

from sqlalchemy import func, select

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.models import Transaction, TransactionUpload, User  # noqa: E402
from app.utils.fingerprint import (  # noqa: E402
    assign_occurrence_indexes,
    generate_transaction_fingerprint,
)

DEMO_USER_NAME = "Demo Fintech User"
DEMO_USER_EMAIL = "demo@smartfintech.local"
SEED_FILE_SHA256 = hashlib.sha256(b"smart-fintech-agent-seed-v1").hexdigest()


def _build_synthetic_rows() -> list[dict]:
    """Build ~6 months of synthetic transactions (Jul 2026 - Dec 2026)."""
    months = [
        (2026, 7),
        (2026, 8),
        (2026, 9),
        (2026, 10),
        (2026, 11),
        (2026, 12),
    ]

    rows: list[dict] = []

    # 8 recurring subscriptions with slight description variations across months
    netflix_descs = [
        "NETFLIX.COM*MUMBAI",
        "NETFLIX SUBSCRIPTION",
        "NETFLIX INDIA RECURRING",
        "NETFLIX.COM*BILLING",
        "NETFLIX SUBSCRIPTION",
        "NETFLIX INDIA AUTO-PAY",
    ]
    spotify_descs = [
        "SPOTIFY INDIA",
        "SPOTIFY*RECURRING",
        "SPOTIFY PREMIUM",
        "SPOTIFY INDIA",
        "SPOTIFY*AUTOPAY",
        "SPOTIFY PREMIUM",
    ]
    yt_descs = [
        "GOOGLE*YOUTUBE PREMIUM",
        "YOUTUBE PREMIUM INDIA",
        "GOOGLE *YOUTUBE",
        "YOUTUBE PREMIUM INDIA",
        "GOOGLE*YOUTUBE PREMIUM",
        "YOUTUBE MEMBERSHIP",
    ]
    icloud_descs = [
        "APPLE.COM/BILL ICLOUD",
        "APPLE SERVICES ICLOUD+",
        "APPLE.COM/BILL",
        "APPLE ICLOUD STORAGE",
        "APPLE.COM/BILL ICLOUD",
        "APPLE SERVICES ICLOUD+",
    ]
    # Duplicate-style overlapping cloud storage / media service alongside iCloud+ & Spotify
    google_one_descs = [
        "GOOGLE*GOOGLE ONE 100GB",
        "GOOGLE ONE STORAGE",
        "GOOGLE*ONE SUBSCRIPTION",
        "GOOGLE ONE 100GB",
        "GOOGLE*GOOGLE ONE",
        "GOOGLE ONE CLOUD",
    ]
    prime_descs = [
        "AMAZON PRIME VIDEO",
        "AMZN PRIME MEMBERSHIP",
        "AMAZON PAY*PRIME",
        "AMAZON PRIME VIDEO",
        "AMZN PRIME MONTHLY",
        "AMAZON PRIME VIDEO",
    ]
    gym_descs = [
        "CULT.FIT MONTHLY",
        "CUREFIT WELLNESS",
        "CULT.FIT*AUTOPAY",
        "CUREFIT FITNESS",
        "CULT.FIT MONTHLY",
        "CULT.FIT MEMBERSHIP",
    ]
    broadband_descs = [
        "AIRTEL BLACK BROADBAND",
        "AIRTEL POSTPAID FIBER",
        "AIRTEL PAYMENTS*FIBER",
        "AIRTEL BLACK BROADBAND",
        "AIRTEL FIBER AUTOPAY",
        "AIRTEL BLACK BROADBAND",
    ]
    ai_descs = [
        "OPENAI *CHATGPT PLUS",
        "CHATGPT SUBSCRIPTION",
        "OPENAI*CHATGPT",
        "OPENAI *CHATGPT PLUS",
        "CHATGPT PLUS RENEWAL",
        "OPENAI *CHATGPT PLUS",
    ]

    for idx, (year, month) in enumerate(months):
        # Price increase example: Netflix increases from 199.00 (Jul-Sep) to 299.00 (Oct-Dec)
        netflix_amount = Decimal("199.00") if idx < 3 else Decimal("299.00")

        rows.extend(
            [
                {
                    "transaction_date": date(year, month, 1),
                    "description": "SALARY CREDIT ACME TECH PVT LTD",
                    "merchant_name": "Acme Tech",
                    "amount": Decimal("85000.00"),
                    "transaction_type": "CREDIT",
                    "reference_id": f"SAL-{year}{month:02d}-001",
                },
                {
                    "transaction_date": date(year, month, 5),
                    "description": netflix_descs[idx],
                    "merchant_name": "Netflix",
                    "amount": netflix_amount,
                    "transaction_type": "DEBIT",
                    "reference_id": None,
                },
                {
                    "transaction_date": date(year, month, 7),
                    "description": spotify_descs[idx],
                    "merchant_name": "Spotify",
                    "amount": Decimal("119.00"),
                    "transaction_type": "DEBIT",
                    "reference_id": None,
                },
                {
                    "transaction_date": date(year, month, 9),
                    "description": yt_descs[idx],
                    "merchant_name": "YouTube Premium",
                    "amount": Decimal("149.00"),
                    "transaction_type": "DEBIT",
                    "reference_id": None,
                },
                {
                    "transaction_date": date(year, month, 11),
                    "description": icloud_descs[idx],
                    "merchant_name": "Apple iCloud+",
                    "amount": Decimal("75.00"),
                    "transaction_type": "DEBIT",
                    "reference_id": None,
                },
                {
                    # Overlapping duplicate-style cloud storage subscription
                    "transaction_date": date(year, month, 12),
                    "description": google_one_descs[idx],
                    "merchant_name": "Google One",
                    "amount": Decimal("130.00"),
                    "transaction_type": "DEBIT",
                    "reference_id": None,
                },
                {
                    "transaction_date": date(year, month, 15),
                    "description": prime_descs[idx],
                    "merchant_name": "Amazon Prime",
                    "amount": Decimal("299.00"),
                    "transaction_type": "DEBIT",
                    "reference_id": None,
                },
                {
                    "transaction_date": date(year, month, 18),
                    "description": gym_descs[idx],
                    "merchant_name": "Cult.fit",
                    "amount": Decimal("1499.00"),
                    "transaction_type": "DEBIT",
                    "reference_id": None,
                },
                {
                    "transaction_date": date(year, month, 21),
                    "description": broadband_descs[idx],
                    "merchant_name": "Airtel Fiber",
                    "amount": Decimal("999.00"),
                    "transaction_type": "DEBIT",
                    "reference_id": None,
                },
                {
                    "transaction_date": date(year, month, 24),
                    "description": ai_descs[idx],
                    "merchant_name": "OpenAI ChatGPT",
                    "amount": Decimal("1650.00"),
                    "transaction_type": "DEBIT",
                    "reference_id": None,
                },
                # Normal non-recurring spending
                {
                    "transaction_date": date(year, month, 3),
                    "description": f"UPI/ZOMATO ORDER {year}{month:02d}",
                    "merchant_name": "Zomato",
                    "amount": Decimal("420.50") + Decimal(idx * 35),
                    "transaction_type": "DEBIT",
                    "reference_id": f"UPI-ZOM-{year}{month:02d}",
                },
                {
                    "transaction_date": date(year, month, 14),
                    "description": "BLINKIT GROCERY EXPRESS",
                    "merchant_name": "Blinkit",
                    "amount": Decimal("785.00") + Decimal(idx * 60),
                    "transaction_type": "DEBIT",
                    "reference_id": None,
                },
                {
                    "transaction_date": date(year, month, 26),
                    "description": "SHELL PETROL STATION",
                    "merchant_name": "Shell",
                    "amount": Decimal("1200.00") + Decimal(idx * 50),
                    "transaction_type": "DEBIT",
                    "reference_id": None,
                },
            ]
        )

    # One annual payment
    rows.append(
        {
            "transaction_date": date(2026, 9, 10),
            "description": "AMAZON PRIME ANNUAL PLAN",
            "merchant_name": "Amazon Prime",
            "amount": Decimal("1499.00"),
            "transaction_type": "DEBIT",
            "reference_id": "UTR-ANNUAL-20260910",
        }
    )

    # Two legitimate identical same-day transactions (exercises occurrence_index 1 & 2)
    rows.extend(
        [
            {
                "transaction_date": date(2026, 11, 20),
                "description": "BLUE TOKAI COFFEE ROASTERS",
                "merchant_name": "Blue Tokai",
                "amount": Decimal("280.00"),
                "transaction_type": "DEBIT",
                "reference_id": None,
            },
            {
                "transaction_date": date(2026, 11, 20),
                "description": "BLUE TOKAI COFFEE ROASTERS",
                "merchant_name": "Blue Tokai",
                "amount": Decimal("280.00"),
                "transaction_type": "DEBIT",
                "reference_id": None,
            },
        ]
    )

    return rows


def seed_demo_data() -> dict[str, int]:
    """Insert demo user, upload record, and synthetic transactions idempotently."""
    if settings.env != "dev":
        raise RuntimeError(
            f"Refusing to run seed_demo_data.py when ENV={settings.env!r}; ENV must be 'dev'."
        )
    if not settings.demo_user_password.strip():
        raise RuntimeError(
            "Refusing to run seed_demo_data.py when DEMO_USER_PASSWORD is unset."
        )

    demo_password_hash = hash_password(settings.demo_user_password)
    synthetic_rows = assign_occurrence_indexes(_build_synthetic_rows())
    inserted_count = 0
    skipped_count = 0

    with SessionLocal() as db:
        user = db.scalar(
            select(User).where(func.lower(User.email) == DEMO_USER_EMAIL.lower())
        )
        if user is None:
            user = User(
                name=DEMO_USER_NAME,
                email=DEMO_USER_EMAIL,
                password_hash=demo_password_hash,
                is_active=True,
            )
            db.add(user)
            db.flush()
        else:
            user.password_hash = demo_password_hash

        upload = db.scalar(
            select(TransactionUpload).where(
                TransactionUpload.user_id == user.id,
                TransactionUpload.file_sha256 == SEED_FILE_SHA256,
            )
        )
        if upload is None:
            upload = TransactionUpload(
                user_id=user.id,
                original_filename="demo_6m_statement.csv",
                storage_key="seed/demo_6m_statement.csv",
                file_type="csv",
                file_sha256=SEED_FILE_SHA256,
                status="COMPLETED",
                total_rows=len(synthetic_rows),
                imported_rows=0,
                rejected_rows=0,
            )
            db.add(upload)
            db.flush()

        existing_fps = set(
            db.scalars(
                select(Transaction.fingerprint).where(Transaction.user_id == user.id)
            ).all()
        )

        for row in synthetic_rows:
            fp = generate_transaction_fingerprint(
                user_id=user.id,
                transaction_date=row["transaction_date"],
                description=row["description"],
                amount=row["amount"],
                transaction_type=row["transaction_type"],
                reference_id=row.get("reference_id"),
                occurrence_index=row["occurrence_index"],
            )
            if fp in existing_fps:
                skipped_count += 1
                continue

            db.add(
                Transaction(
                    user_id=user.id,
                    upload_id=upload.id,
                    transaction_date=row["transaction_date"],
                    description=row["description"],
                    merchant_name=row.get("merchant_name"),
                    amount=row["amount"],
                    transaction_type=row["transaction_type"],
                    reference_id=row.get("reference_id"),
                    fingerprint=fp,
                )
            )
            existing_fps.add(fp)
            inserted_count += 1

        upload.total_rows = len(synthetic_rows)
        upload.imported_rows = upload.imported_rows + inserted_count
        upload.status = "COMPLETED"
        db.commit()

    return {
        "total_generated": len(synthetic_rows),
        "inserted": inserted_count,
        "skipped": skipped_count,
    }


if __name__ == "__main__":
    try:
        summary = seed_demo_data()
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    print(
        "Demo seed completed: "
        f"total={summary['total_generated']}, "
        f"inserted={summary['inserted']}, "
        f"skipped={summary['skipped']}"
    )
