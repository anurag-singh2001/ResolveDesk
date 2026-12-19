"""Record version-bound HQ review without changing the audience of existing PDFs."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The existing tenant_id, forced RLS and tenant policy remain in place.
    op.execute("SET LOCAL lock_timeout = '5s'")
    for column in (
        sa.Column("review_manifest", sa.String(64)),
        sa.Column("reviewed_by", sa.UUID()),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("category", sa.String(16)),
        sa.Column("public_passage", JSONB(none_as_null=True)),
        sa.Column("review_binding", sa.String(64)),
    ):
        op.add_column("policy_documents", column)
    op.create_foreign_key(
        "fk_policy_documents_reviewed_by",
        "policy_documents",
        "users",
        ["tenant_id", "reviewed_by"],
        ["tenant_id", "id"],
    )
    op.create_check_constraint(
        "ck_policy_review_complete",
        "policy_documents",
        "(reviewed_by IS NULL AND reviewed_at IS NULL AND category IS NULL "
        "AND public_passage IS NULL AND review_binding IS NULL "
        "AND (status <> 'published' OR review_manifest IS NULL)) OR "
        "(source_type = 'pdf' AND status <> 'draft' AND review_manifest IS NOT NULL "
        "AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL "
        "AND category IS NOT NULL AND category IN ('policy','sop','catalogue') "
        "AND review_binding IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_policy_review_complete", "policy_documents", type_="check")
    op.drop_constraint("fk_policy_documents_reviewed_by", "policy_documents", type_="foreignkey")
    for column in (
        "review_binding",
        "public_passage",
        "category",
        "reviewed_at",
        "reviewed_by",
        "review_manifest",
    ):
        op.drop_column("policy_documents", column)
