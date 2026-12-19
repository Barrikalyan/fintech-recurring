from datetime import date
from decimal import Decimal
import uuid

import pytest

from app.utils.fingerprint import (
    assign_occurrence_indexes,
    generate_transaction_fingerprint,
)


def test_identical_reimport_produces_same_fingerprint() -> None:
    user_id = uuid.uuid4()
    row = {
        "transaction_date": date(2026, 12, 5),
        "description": "  netflix   subscription  ",
        "amount": Decimal("199.00"),
        "transaction_type": "DEBIT",
        "reference_id": None,
    }

    first_import = assign_occurrence_indexes([row])
    second_import = assign_occurrence_indexes([row])

    fp1 = generate_transaction_fingerprint(
        user_id=user_id,
        transaction_date=first_import[0]["transaction_date"],
        description=first_import[0]["description"],
        amount=first_import[0]["amount"],
        transaction_type=first_import[0]["transaction_type"],
        reference_id=first_import[0]["reference_id"],
        occurrence_index=first_import[0]["occurrence_index"],
    )
    fp2 = generate_transaction_fingerprint(
        user_id=user_id,
        transaction_date=second_import[0]["transaction_date"],
        description="NETFLIX SUBSCRIPTION",
        amount=Decimal("199"),
        transaction_type="debit",
        reference_id=None,
        occurrence_index=second_import[0]["occurrence_index"],
    )
    assert fp1 == fp2
    assert len(fp1) == 64


def test_two_identical_rows_in_single_file_get_distinct_fingerprints() -> None:
    user_id = uuid.uuid4()
    rows = [
        {
            "transaction_date": date(2026, 11, 20),
            "description": "BLUE TOKAI COFFEE",
            "amount": Decimal("280.00"),
            "transaction_type": "DEBIT",
            "reference_id": None,
        },
        {
            "transaction_date": date(2026, 11, 20),
            "description": "blue  tokai coffee",
            "amount": Decimal("280.00"),
            "transaction_type": "DEBIT",
            "reference_id": None,
        },
    ]
    indexed = assign_occurrence_indexes(rows)
    assert [r["occurrence_index"] for r in indexed] == [1, 2]

    fps = [
        generate_transaction_fingerprint(
            user_id=user_id,
            transaction_date=r["transaction_date"],
            description=r["description"],
            amount=r["amount"],
            transaction_type=r["transaction_type"],
            reference_id=r["reference_id"],
            occurrence_index=r["occurrence_index"],
        )
        for r in indexed
    ]
    assert fps[0] != fps[1]


def test_reference_id_overrides_occurrence_index() -> None:
    user_id = uuid.uuid4()
    fp_ref_1 = generate_transaction_fingerprint(
        user_id=user_id,
        transaction_date=date(2026, 12, 1),
        description="SALARY CREDIT",
        amount=Decimal("85000.00"),
        transaction_type="CREDIT",
        reference_id="UTR-1001",
        occurrence_index=1,
    )
    fp_ref_1_dup_occ = generate_transaction_fingerprint(
        user_id=user_id,
        transaction_date=date(2026, 12, 1),
        description="SALARY CREDIT",
        amount=Decimal("85000.00"),
        transaction_type="CREDIT",
        reference_id="UTR-1001",
        occurrence_index=2,
    )
    fp_ref_2 = generate_transaction_fingerprint(
        user_id=user_id,
        transaction_date=date(2026, 12, 1),
        description="SALARY CREDIT",
        amount=Decimal("85000.00"),
        transaction_type="CREDIT",
        reference_id="UTR-1002",
        occurrence_index=1,
    )
    fp_ref_1_diff_desc = generate_transaction_fingerprint(
        user_id=user_id,
        transaction_date=date(2026, 12, 1),
        description="NEFT CR COMPANY PAYROLL",
        amount=Decimal("85000.00"),
        transaction_type="CREDIT",
        reference_id="  UTR-1001 ",
        occurrence_index=1,
    )
    assert fp_ref_1 == fp_ref_1_dup_occ
    assert fp_ref_1 == fp_ref_1_diff_desc
    assert fp_ref_1 != fp_ref_2


def test_float_amount_rejected() -> None:
    with pytest.raises(TypeError):
        generate_transaction_fingerprint(
            user_id=uuid.uuid4(),
            transaction_date=date(2026, 12, 1),
            description="FLOAT TEST",
            amount=199.0,  # type: ignore[arg-type]
            transaction_type="DEBIT",
        )
