"""S25.10: growth_manual_spend.idempotency_key, so one saved form is one entry.

The page sends one key per form. The unique index makes a repeat (a second click, or a retry after
a lost answer) find the first entry instead of adding the same money twice; entries are append-only,
so a duplicate could not be removed afterwards. The key belongs to the person who typed the entry.
Entries made before this, and calls without a key, keep NULL and are not limited.

A plain column on an existing tenant-owned table: RLS and the append-only grants (0036) already
cover it. The downgrade drops the keys only; every entry stays.

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("growth_manual_spend", sa.Column("idempotency_key", sa.String(64)))
    op.create_index(
        "uq_growth_manual_spend_key",
        "growth_manual_spend",
        ["tenant_id", "entered_by", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_growth_manual_spend_key", table_name="growth_manual_spend")
    op.drop_column("growth_manual_spend", "idempotency_key")
