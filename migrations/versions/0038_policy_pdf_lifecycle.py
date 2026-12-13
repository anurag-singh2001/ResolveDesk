"""Add lifecycle metadata for tenant-uploaded policy PDFs.

Revision ID: 0038
Revises: 0037
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0038"
down_revision: str | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "policy_documents",
        sa.Column("source_type", sa.String(16), nullable=False, server_default="markdown"),
    )
    op.add_column(
        "policy_documents",
        sa.Column("status", sa.String(16), nullable=False, server_default="published"),
    )
    op.add_column("policy_documents", sa.Column("uploaded_by", sa.UUID(), nullable=True))
    op.add_column("policy_documents", sa.Column("page_count", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_policy_documents_uploaded_by",
        "policy_documents",
        "users",
        ["tenant_id", "uploaded_by"],
        ["tenant_id", "id"],
    )
    op.create_check_constraint(
        "ck_policy_document_status",
        "policy_documents",
        "status IN ('draft', 'published', 'revoked')",
    )
    op.create_check_constraint(
        "ck_policy_document_source_type",
        "policy_documents",
        "source_type IN ('markdown', 'pdf')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_policy_document_source_type", "policy_documents", type_="check")
    op.drop_constraint("ck_policy_document_status", "policy_documents", type_="check")
    op.drop_constraint("fk_policy_documents_uploaded_by", "policy_documents", type_="foreignkey")
    op.drop_column("policy_documents", "uploaded_by")
    op.drop_column("policy_documents", "status")
    op.drop_column("policy_documents", "source_type")
    op.drop_column("policy_documents", "page_count")
