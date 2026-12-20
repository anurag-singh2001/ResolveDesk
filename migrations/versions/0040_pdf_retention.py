"""Freeze per-tenant policy retirement deadlines under existing forced RLS."""

import sqlalchemy as sa
from alembic import op

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column(
        "organizations",
        sa.Column("pdf_retention_days", sa.Integer(), nullable=False, server_default="7"),
    )
    op.create_check_constraint(
        "ck_pdf_retention_days", "organizations", "pdf_retention_days BETWEEN 1 AND 30"
    )
    for field in ("retired_at", "purge_due_at", "purged_at"):
        op.add_column("policy_documents", sa.Column(field, sa.DateTime(timezone=True)))
    for field in ("retirement_reason", "retention_hold"):
        op.add_column("policy_documents", sa.Column(field, sa.String(16)))
    op.create_check_constraint(
        "ck_pdf_retirement",
        "policy_documents",
        "(retention_hold IS NULL OR (source_type='pdf' AND purged_at IS NULL "
        "AND retention_hold IN ('legal','investigation'))) AND "
        "((retired_at IS NULL AND purge_due_at IS NULL AND purged_at IS NULL AND "
        "(retirement_reason IS NULL OR (source_type='pdf' AND status='revoked' "
        "AND retirement_reason='quarantined'))) OR "
        "(source_type='pdf' AND status='revoked' AND retired_at IS NOT NULL AND "
        "retirement_reason IS NOT NULL AND retirement_reason IN "
        "('expired','draft_expired','revoked','superseded') AND purge_due_at IS NOT NULL AND "
        "purge_due_at BETWEEN retired_at + interval '24 hours' AND "
        "retired_at + interval '720 hours' AND (purged_at IS NULL OR purged_at>=purge_due_at)))",
    )


def downgrade() -> None:
    op.drop_constraint("ck_pdf_retirement", "policy_documents", type_="check")
    for field in ("retired_at", "purge_due_at", "purged_at", "retirement_reason", "retention_hold"):
        op.drop_column("policy_documents", field)
    op.drop_constraint("ck_pdf_retention_days", "organizations", type_="check")
    op.drop_column("organizations", "pdf_retention_days")
