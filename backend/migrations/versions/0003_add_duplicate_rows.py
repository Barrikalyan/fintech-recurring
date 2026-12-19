"""Add duplicate_rows column to transaction_uploads.

Revision ID: 0003_add_duplicate_rows
Revises: 0002_add_audit_logs
Create Date: 2026-12-19 12:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0003_add_duplicate_rows"
down_revision: Union[str, None] = "0002_add_audit_logs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "transaction_uploads",
        sa.Column(
            "duplicate_rows",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("transaction_uploads", "duplicate_rows")
