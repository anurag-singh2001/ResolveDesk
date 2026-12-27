"""Models. Every tenant-owned table carries tenant_id and is protected by RLS (see migrations).
Money columns end in _paise and are bigint (hard rule 3)."""

import uuid
from datetime import date, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

ROLES = ("customer", "location_manager", "franchisee_owner", "hq_owner")
EMBEDDING_DIMS = 384  # BAAI/bge-small-en-v1.5


class Base(DeclarativeBase):
    pass


class TenantOwned:
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )  # kept current by the set_updated_at trigger (migration 0002), also for raw SQL


class Organization(TenantOwned, Base):
    """The tenant itself: tenant_id == id, so the same RLS policy applies."""

    __tablename__ = "organizations"
    __table_args__ = (
        CheckConstraint("tenant_id = id", name="ck_organizations_tenant_is_self"),
        UniqueConstraint("slug", name="uq_organizations_slug"),
        CheckConstraint("pdf_retention_days BETWEEN 1 AND 30", name="ck_pdf_retention_days"),
    )

    slug: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    vertical_pack: Mapped[str] = mapped_column(String(64), nullable=False)
    pdf_retention_days: Mapped[int] = mapped_column(Integer, server_default="7")


class Brand(TenantOwned, Base):
    __tablename__ = "brands"
    __table_args__ = (
        UniqueConstraint("tenant_id", "slug", name="uq_brands_tenant_slug"),
        # Target for composite FKs: children reference (tenant_id, id) so they can't cross tenants.
        UniqueConstraint("tenant_id", "id", name="uq_brands_tenant_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    slug: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)


class Location(TenantOwned, Base):
    __tablename__ = "locations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "slug", name="uq_locations_tenant_slug"),
        UniqueConstraint("tenant_id", "id", name="uq_locations_tenant_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    slug: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)


class LocationBrand(TenantOwned, Base):
    """Which brands a location serves (one kitchen can serve several brands)."""

    __tablename__ = "location_brands"
    __table_args__ = (
        UniqueConstraint("tenant_id", "location_id", "brand_id", name="uq_location_brands"),
        ForeignKeyConstraint(
            ["tenant_id", "location_id"],
            ["locations.tenant_id", "locations.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "brand_id"], ["brands.tenant_id", "brands.id"], ondelete="CASCADE"
        ),
    )

    location_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    brand_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)


class User(TenantOwned, Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("tenant_id", "email", name="uq_users_tenant_email"),
        UniqueConstraint("tenant_id", "id", name="uq_users_tenant_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    # bcrypt hash; NULL = this user can't log in with a password (migration 0013).
    password_hash: Mapped[str | None] = mapped_column(Text)
    # The hash is of a demo password from the tenant folder: only accepted while demo
    # accounts are enabled (DEMO_AUTH on, not prod), even if the hash is still stored.
    password_is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    # Set by the erasure flow (migration 0018): the account is dead; load_context refuses it,
    # so a token issued earlier stops working on its next request.
    erased_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LoginFailure(TenantOwned, Base):
    """One failed login for (tenant, email), for the lockout window (migration 0013).

    The email is stored as a sha256 of its normalised form: attackers type arbitrary
    strings here, and the table only needs to count them. Insert/select/delete for the app.
    """

    __tablename__ = "login_failures"
    __table_args__ = (Index("ix_login_failures_key_time", "tenant_id", "email_hash", "failed_at"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    email_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    failed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Membership(TenantOwned, Base):
    """A user's role. Scope rows live in membership_brands / membership_locations.
    Only hq_owner sees the whole org; scoped roles with no rows see nothing (tenancy.py)."""

    __tablename__ = "memberships"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "user_id"], ["users.tenant_id", "users.id"], ondelete="CASCADE"
        ),
        CheckConstraint(
            "role IN ('customer', 'location_manager', 'franchisee_owner', 'hq_owner')",
            name="ck_memberships_role",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_memberships_tenant_id"),
        UniqueConstraint("tenant_id", "user_id", name="uq_memberships_tenant_user"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)


class MembershipBrand(TenantOwned, Base):
    __tablename__ = "membership_brands"
    __table_args__ = (
        UniqueConstraint("tenant_id", "membership_id", "brand_id", name="uq_membership_brands"),
        ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["memberships.tenant_id", "memberships.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "brand_id"], ["brands.tenant_id", "brands.id"], ondelete="CASCADE"
        ),
    )

    membership_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    brand_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)


class MembershipLocation(TenantOwned, Base):
    __tablename__ = "membership_locations"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "membership_id", "location_id", name="uq_membership_locations"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["memberships.tenant_id", "memberships.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "location_id"],
            ["locations.tenant_id", "locations.id"],
            ondelete="CASCADE",
        ),
    )

    membership_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    location_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)


class VerticalPackRow(Base):
    """Platform-wide pack definition (not tenant-owned, so no tenant_id / RLS)."""

    __tablename__ = "vertical_packs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    definition: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TenantSetting(TenantOwned, Base):
    """One override. Neither brand nor location = org level."""

    __tablename__ = "tenant_settings"
    __table_args__ = (
        CheckConstraint(
            "brand_id IS NULL OR location_id IS NULL", name="ck_tenant_settings_one_scope"
        ),
        UniqueConstraint(
            "tenant_id",
            "brand_id",
            "location_id",
            "key",
            name="uq_tenant_settings_scope_key",
            postgresql_nulls_not_distinct=True,
        ),
        ForeignKeyConstraint(["tenant_id", "brand_id"], ["brands.tenant_id", "brands.id"]),
        ForeignKeyConstraint(["tenant_id", "location_id"], ["locations.tenant_id", "locations.id"]),
    )

    brand_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    location_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    key: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)


class FeatureFlag(TenantOwned, Base):
    __tablename__ = "feature_flags"
    __table_args__ = (UniqueConstraint("tenant_id", "key", name="uq_feature_flags_key"),)

    key: Mapped[str] = mapped_column(String(100), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)


class CatalogueItem(TenantOwned, Base):
    __tablename__ = "catalogue_items"
    __table_args__ = (
        UniqueConstraint("tenant_id", "sku", name="uq_catalogue_items_sku"),
        ForeignKeyConstraint(["tenant_id", "brand_id"], ["brands.tenant_id", "brands.id"]),
        CheckConstraint("price_paise >= 0", name="ck_catalogue_items_price"),
    )

    brand_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    price_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)


# --- Canonical commerce data (what connectors translate source systems into) -------------


def _fk(column: str, target: str, ondelete: str | None = None) -> ForeignKeyConstraint:
    """Composite (tenant_id, x) -> target(tenant_id, id): a row can't point across tenants."""
    return ForeignKeyConstraint(
        ["tenant_id", column], [f"{target}.tenant_id", f"{target}.id"], ondelete=ondelete
    )


class Customer(TenantOwned, Base):
    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_customers_tenant_id"),
        UniqueConstraint("tenant_id", "external_ref", name="uq_customers_external_ref"),
        # Removing a login user unlinks the customer; only user_id is cleared (migration 0007).
        ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["users.tenant_id", "users.id"],
            ondelete="SET NULL (user_id)",
            name="customers_tenant_id_user_id_fkey",
        ),
        _fk("home_location_id", "locations"),
    )

    external_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20))  # not unique: real data has dupes
    email: Mapped[str | None] = mapped_column(String(320))
    # Set only for customers who can log in; ownership checks go through this link.
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    home_location_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # The customer's own choice (en / hi-Latn / hi); never inferred. Migration 0019.
    preferred_language: Mapped[str] = mapped_column(String(10), nullable=False, server_default="en")
    attributes: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")


class Transaction(TenantOwned, Base):
    """An order (delivery, pickup or counter)."""

    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_transactions_tenant_id"),
        UniqueConstraint("tenant_id", "source", "external_ref", name="uq_transactions_source_ref"),
        _fk("customer_id", "customers"),
        _fk("brand_id", "brands"),
        _fk("location_id", "locations"),
        CheckConstraint("total_paise >= 0", name="ck_transactions_total"),
        CheckConstraint(
            "status IN ('placed', 'completed', 'cancelled')", name="ck_transactions_status"
        ),
        # Order lookups: a customer's orders, and a location's orders by time (migration 0006).
        Index("ix_transactions_tenant_customer", "tenant_id", "customer_id"),
        Index("ix_transactions_tenant_location_placed", "tenant_id", "location_id", "placed_at"),
    )

    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    brand_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    location_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    external_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    placed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    total_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    attributes: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")


class LineItem(TenantOwned, Base):
    __tablename__ = "line_items"
    __table_args__ = (
        _fk("transaction_id", "transactions", ondelete="CASCADE"),
        CheckConstraint("quantity > 0", name="ck_line_items_quantity"),
        CheckConstraint(
            "quantity_fulfilled BETWEEN 0 AND quantity", name="ck_line_items_fulfilled"
        ),
        CheckConstraint(
            "unit_price_paise >= 0 AND total_paise = unit_price_paise * quantity",
            name="ck_line_items_money",
        ),
    )

    transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    # Less than quantity = item missing from the order.
    quantity_fulfilled: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)


class Payment(TenantOwned, Base):
    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_payments_tenant_id"),
        _fk("transaction_id", "transactions", ondelete="CASCADE"),
        CheckConstraint("amount_paise > 0", name="ck_payments_amount"),
        CheckConstraint(
            "status IN ('captured', 'failed', 'refunded', 'partially_refunded')",
            name="ck_payments_status",
        ),
    )

    transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    method: Mapped[str] = mapped_column(String(16), nullable=False)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    provider_reference: Mapped[str] = mapped_column(String(64), nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Fulfilment(TenantOwned, Base):
    __tablename__ = "fulfilments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "transaction_id", name="uq_fulfilments_transaction"),
        _fk("transaction_id", "transactions", ondelete="CASCADE"),
        CheckConstraint(
            "status IN ('pending', 'completed', 'cancelled')", name="ck_fulfilments_status"
        ),
    )

    transaction_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # delivery | pickup | counter
    promised_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    # e.g. {"wrong_item": true}; lateness is derived from promised_at vs completed_at.
    attributes: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")


class Ticket(TenantOwned, Base):
    __tablename__ = "tickets"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_tickets_tenant_id"),
        _fk("customer_id", "customers"),
        _fk("transaction_id", "transactions"),
        # A live case's conversation (migration 0011). Clearing a case only unlinks it.
        ForeignKeyConstraint(
            ["tenant_id", "case_id"],
            ["cases.tenant_id", "cases.id"],
            ondelete="SET NULL (case_id)",
            name="fk_tickets_case",
        ),
        CheckConstraint(
            "status IN ('open', 'resolved', 'escalated', 'closed')", name="ck_tickets_status"
        ),
    )

    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    case_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)


class TicketMessage(TenantOwned, Base):
    __tablename__ = "ticket_messages"
    __table_args__ = (
        _fk("ticket_id", "tickets", ondelete="CASCADE"),
        CheckConstraint(
            "author IN ('customer', 'system', 'staff')", name="ck_ticket_messages_author"
        ),
        CheckConstraint(
            "kind IS NULL OR kind IN ('template', 'note')", name="ck_ticket_messages_kind"
        ),
        # Same-tenant sender only; deleting the user clears only sender_user_id (migration 0022).
        ForeignKeyConstraint(
            ["tenant_id", "sender_user_id"],
            ["users.tenant_id", "users.id"],
            ondelete="SET NULL (sender_user_id)",
            name="fk_ticket_messages_sender",
        ),
        Index(
            "uq_ticket_messages_idem",
            "tenant_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    ticket_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    author: Mapped[str] = mapped_column(String(16), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Staff messages only (S7.6, migration 0022): a code-owned template or a labelled note.
    kind: Mapped[str | None] = mapped_column(String(16))
    template_id: Mapped[str | None] = mapped_column(String(48))
    sender_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    idempotency_key: Mapped[str | None] = mapped_column(String(160))


class Consent(TenantOwned, Base):
    __tablename__ = "consents"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "customer_id", "channel", "purpose", name="uq_consents_scope"
        ),
        _fk("customer_id", "customers", ondelete="CASCADE"),
    )

    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    channel: Mapped[str] = mapped_column(String(16), nullable=False)  # whatsapp | sms | email
    purpose: Mapped[str] = mapped_column(String(16), nullable=False)  # marketing | service
    granted: Mapped[bool] = mapped_column(Boolean, nullable=False)


class ConsentEvent(TenantOwned, Base):
    """Append-only history of consent decisions (migration 0018). `consents` holds the current
    state; each grant or withdrawal also adds a row here, so a withdrawal never overwrites the
    evidence that consent was given. The app role may only INSERT/SELECT."""

    __tablename__ = "consent_events"
    # RESTRICT: evidence must not vanish with a customer row. Owner-run reseed and test cleanup
    # delete the events first (TENANT_MODELS order); the app role can delete neither.
    __table_args__ = (_fk("customer_id", "customers", ondelete="RESTRICT"),)

    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    purpose: Mapped[str] = mapped_column(String(16), nullable=False)
    granted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)  # customer | erasure
    notice_version: Mapped[str] = mapped_column(String(16), nullable=False)


class DataRequest(TenantOwned, Base):
    """A customer's erasure request (migration 0018). Staff see it; only code executes it.
    `deferred` always carries a reason code, so a request is never silently dropped."""

    __tablename__ = "data_requests"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_data_requests_tenant_id"),
        _fk("customer_id", "customers", ondelete="CASCADE"),
        # One active request per customer, enforced by the database.
        Index(
            "uq_data_requests_active",
            "tenant_id",
            "customer_id",
            unique=True,
            postgresql_where=text("status IN ('pending_approval', 'deferred')"),
        ),
        CheckConstraint("kind IN ('erasure')", name="ck_data_requests_kind"),
        CheckConstraint(
            "status IN ('pending_approval', 'deferred', 'completed', 'withdrawn', 'rejected')",
            name="ck_data_requests_status",
        ),
    )

    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(32))
    deferred_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # What happened to the one completion message (migration 0032): sent | failed | unknown |
    # expired | none (nowhere to send). NULL until the message reaches a final state.
    completion_message: Mapped[str | None] = mapped_column(String(16))


class ErasureNotice(TenantOwned, Base):
    """Where to send the one "your erasure is done" message (migration 0030, owner decision P4).

    The customer's contact is wiped when the erasure runs, so the destination is copied here at
    request time, for this one purpose, and the row is deleted as soon as the send reaches a
    final state or `expires_at` (7 days after the request) passes, whichever is first. It is
    the only place a destination outlives the erasure. Nothing else about the customer is
    copied, and the destination is never logged or audited."""

    __tablename__ = "erasure_notices"
    __table_args__ = (
        _fk("request_id", "data_requests", ondelete="CASCADE"),
        UniqueConstraint("tenant_id", "request_id", name="uq_erasure_notices_request"),
        CheckConstraint("channel IN ('phone', 'email')", name="ck_erasure_notices_channel"),
        CheckConstraint("state IN ('queued', 'sending')", name="ck_erasure_notices_state"),
    )

    request_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    channel: Mapped[str] = mapped_column(String(8), nullable=False)
    destination: Mapped[str] = mapped_column(String(320), nullable=False)
    language: Mapped[str] = mapped_column(String(8), nullable=False)
    state: Mapped[str] = mapped_column(String(8), nullable=False, server_default="queued")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


# --- Engine (PROJECT.md section 7 "Engine", "Money", "Trust") ---------------------------


class Case(TenantOwned, Base):
    __tablename__ = "cases"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_cases_tenant_id"),
        _fk("customer_id", "customers"),
        _fk("transaction_id", "transactions"),
        # Clears only owner_user_id when the user is deleted (migration 0021).
        ForeignKeyConstraint(
            ["tenant_id", "owner_user_id"],
            ["users.tenant_id", "users.id"],
            ondelete="SET NULL (owner_user_id)",
            name="fk_cases_owner_user",
        ),
        CheckConstraint(
            "status IN ('open', 'investigating', 'awaiting_info', 'awaiting_approval', "
            "'executing', 'resolved', 'escalated', 'closed')",
            name="ck_cases_status",
        ),
        CheckConstraint(
            "language IS NULL OR language IN ('en', 'hi-Latn', 'hi')", name="ck_cases_language"
        ),
        CheckConstraint(
            "language_pending IS NULL OR language_pending IN ('en', 'hi-Latn', 'hi')",
            name="ck_cases_language_pending",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "closed_by_user_id"],
            ["users.tenant_id", "users.id"],
            ondelete="SET NULL (closed_by_user_id)",
            name="fk_cases_closed_by_user",
        ),
        CheckConstraint(
            "close_reason IS NULL OR close_reason IN "
            "('resolved', 'no_remedy', 'duplicate', 'unreachable')",
            name="ck_cases_close_reason",
        ),
    )

    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    category: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # DB/admin only (no API path): the retention job skips held cases (migration 0017).
    legal_hold: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    # Reply language, detected from the customer's own messages (S7.12, migration 0020). NULL =
    # not decided yet; `language_pending` is a different label seen once, awaiting a second.
    language: Mapped[str | None] = mapped_column(String(10))
    language_pending: Mapped[str | None] = mapped_column(String(10))
    # Who is responsible once the case needs a person (S7.2, app/engine/routing.py).
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # The remedy option the customer picked where the category's rule lists several (S7.9,
    # migration 0024). Only an option code from the pack; code re-checks it against the rule.
    remedy_choice: Mapped[str | None] = mapped_column(String(32))
    owner_assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set when staff close the case (S7.6, migration 0022).
    close_reason: Mapped[str | None] = mapped_column(String(16))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class WorkflowRun(TenantOwned, Base):
    __tablename__ = "workflow_runs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_workflow_runs_tenant_id"),
        UniqueConstraint("tenant_id", "id", "case_id", name="uq_workflow_runs_tenant_id_case"),
        _fk("case_id", "cases", ondelete="CASCADE"),
        CheckConstraint(
            "status IN ('running', 'paused', 'completed', 'escalated', 'failed')",
            name="ck_workflow_runs_status",
        ),
        CheckConstraint("step_count >= 0 AND llm_calls >= 0", name="ck_workflow_runs_counters"),
    )

    case_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    step_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    llm_calls: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    error: Mapped[str | None] = mapped_column(Text)


class ActionProposal(TenantOwned, Base):
    """Immutable (UPDATE blocked by trigger). payload_hash = sha256 of canonical JSON of
    {action, case_id, params}; approvals reference (id, payload_hash) together."""

    __tablename__ = "action_proposals"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_action_proposals_tenant_id"),
        UniqueConstraint("tenant_id", "id", "payload_hash", name="uq_action_proposals_id_hash"),
        _fk("case_id", "cases", ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "run_id", "case_id"],
            ["workflow_runs.tenant_id", "workflow_runs.id", "workflow_runs.case_id"],
            name="fk_action_proposals_run_case",
        ),
        CheckConstraint("payload_hash ~ '^[0-9a-f]{64}$'", name="ck_action_proposals_hash"),
        CheckConstraint(
            "(amount_param IS NULL AND amount_paise IS NULL) OR "
            "(amount_param IS NOT NULL AND (params ->> amount_param)::bigint = amount_paise)",
            name="ck_action_proposals_amount_matches_params",
        ),
        CheckConstraint(
            "amount_paise IS NULL OR amount_paise > 0", name="ck_action_proposals_amount"
        ),
        CheckConstraint("risk IN ('low', 'medium', 'high')", name="ck_action_proposals_risk"),
    )

    case_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    params: Mapped[dict] = mapped_column(JSONB, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    amount_paise: Mapped[int | None] = mapped_column(BigInteger)
    # Which param amount_paise was copied from; a DB check keeps the two equal.
    amount_param: Mapped[str | None] = mapped_column(String(64))
    risk: Mapped[str] = mapped_column(String(8), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    citations: Mapped[list] = mapped_column(JSONB, nullable=False, server_default="[]")
    validation: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    # The staff user who proposed it (S7.5); NULL for engine/agent proposals. No FK: this table
    # is immutable, and an erased user must not trigger an UPDATE (migration 0022).
    proposed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class ProposalSupersession(TenantOwned, Base):
    """An approver switched a pending proposal to another remedy (S7.10). Proposals are
    immutable, so the old one is marked by this append-only link, never edited. A superseded
    proposal can no longer be decided or executed."""

    __tablename__ = "proposal_supersessions"
    __table_args__ = (
        _fk("old_proposal_id", "action_proposals", ondelete="CASCADE"),
        _fk("new_proposal_id", "action_proposals", ondelete="CASCADE"),
        _fk("switched_by", "users"),
        CheckConstraint("old_proposal_id <> new_proposal_id", name="ck_supersession_distinct"),
        UniqueConstraint("tenant_id", "old_proposal_id", name="uq_supersession_old"),
        UniqueConstraint("tenant_id", "new_proposal_id", name="uq_supersession_new"),
    )

    old_proposal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    new_proposal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    switched_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)


class ProposalOffer(TenantOwned, Base):
    """An approver asked the customer to choose between two remedies (S8.10). One row per
    proposal. The two options are stored as code-computed rows ({code, action, amount_paise});
    the customer's answer is write-once (a trigger refuses a second one). While the question is
    open (unanswered and before `expires_at`) the proposal cannot be approved. The proposal
    itself stays immutable and undecided: a pick supersedes it with a new proposal."""

    __tablename__ = "proposal_offers"
    __table_args__ = (
        _fk("proposal_id", "action_proposals", ondelete="CASCADE"),
        _fk("case_id", "cases", ondelete="CASCADE"),
        _fk("asked_by", "users"),
        _fk("new_proposal_id", "action_proposals"),
        UniqueConstraint("tenant_id", "proposal_id", name="uq_proposal_offers_proposal"),
        CheckConstraint(
            "(chosen_code IS NULL) = (chosen_at IS NULL)", name="ck_proposal_offers_answer"
        ),
        CheckConstraint(
            "(chosen_code IS NULL) = (new_proposal_id IS NULL)", name="ck_proposal_offers_pick"
        ),
        CheckConstraint("expires_at > asked_at", name="ck_proposal_offers_deadline"),
        CheckConstraint(
            "closed_reason IS NULL OR (chosen_code IS NULL AND closed_reason = 'safety_review')",
            name="ck_proposal_offers_closed",
        ),
    )

    proposal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    case_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    asked_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    options: Mapped[list] = mapped_column(JSONB, nullable=False)
    chosen_code: Mapped[str | None] = mapped_column(String(32))
    chosen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    new_proposal_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    closed_reason: Mapped[str | None] = mapped_column(String(24))


class Approval(TenantOwned, Base):
    """One decision per proposal, bound to the hash the approver saw (hard rule 6)."""

    __tablename__ = "approvals"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_approvals_tenant_id"),
        UniqueConstraint("tenant_id", "proposal_id", name="uq_approvals_one_per_proposal"),
        ForeignKeyConstraint(
            ["tenant_id", "proposal_id", "payload_hash"],
            [
                "action_proposals.tenant_id",
                "action_proposals.id",
                "action_proposals.payload_hash",
            ],
            ondelete="CASCADE",
        ),
        _fk("decided_by", "users"),
        CheckConstraint("decision IN ('approved', 'rejected')", name="ck_approvals_decision"),
        CheckConstraint("mode IN ('human', 'auto')", name="ck_approvals_mode"),
        CheckConstraint(
            "(mode = 'human') = (decided_by IS NOT NULL)", name="ck_approvals_human_has_user"
        ),
        CheckConstraint("expires_at > decided_at", name="ck_approvals_expiry"),
        CheckConstraint(
            "expires_at <= decided_at + interval '7 days'", name="ck_approvals_expiry_cap"
        ),
        # Target for executions: (approval, its proposal, decision) must match together.
        UniqueConstraint("tenant_id", "id", "proposal_id", "decision", name="uq_approvals_binding"),
    )

    proposal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    mode: Mapped[str] = mapped_column(String(8), nullable=False)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)


EXECUTION_STATUSES = "('submitted', 'processing', 'succeeded', 'failed', 'unknown')"


class Execution(TenantOwned, Base):
    __tablename__ = "executions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_executions_tenant_id"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_executions_key"),
        UniqueConstraint("tenant_id", "proposal_id", name="uq_executions_one_per_proposal"),
        _fk("proposal_id", "action_proposals", ondelete="CASCADE"),
        # Only an APPROVED approval OF THIS proposal can back an execution.
        ForeignKeyConstraint(
            ["tenant_id", "approval_id", "proposal_id", "approval_decision"],
            ["approvals.tenant_id", "approvals.id", "approvals.proposal_id", "approvals.decision"],
            ondelete="CASCADE",
            name="fk_executions_approved_approval_of_proposal",
        ),
        CheckConstraint("approval_decision = 'approved'", name="ck_executions_only_approved"),
        CheckConstraint(f"status IN {EXECUTION_STATUSES}", name="ck_executions_status"),
    )

    proposal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    approval_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    approval_decision: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="approved"
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    provider_reference: Mapped[str | None] = mapped_column(String(64))
    error: Mapped[str | None] = mapped_column(Text)
    # True only where we know no request reached the provider (refused, released).
    never_sent: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")


class Verification(TenantOwned, Base):
    __tablename__ = "verifications"
    __table_args__ = (
        _fk("execution_id", "executions", ondelete="CASCADE"),
        CheckConstraint(
            "status IN ('verified', 'mismatch', 'unknown')", name="ck_verifications_status"
        ),
    )

    execution_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")


class RefundOperation(TenantOwned, Base):
    """The money ledger for refunds (PROJECT.md section 10). Reserved before the provider call,
    so the refundable balance check can count in-flight refunds."""

    __tablename__ = "refund_operations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_refund_operations_key"),
        # One reservation per proposal; a trigger checks amount + order match it (0009).
        UniqueConstraint("tenant_id", "proposal_id", name="uq_refund_operations_one_per_proposal"),
        _fk("transaction_id", "transactions"),
        _fk("proposal_id", "action_proposals"),
        CheckConstraint("amount_paise > 0", name="ck_refund_operations_amount"),
        CheckConstraint(
            "status IN ('reserved', 'submitted', 'succeeded', 'failed', 'unknown', "
            "'pending_reconciliation', 'released')",
            name="ck_refund_operations_status",
        ),
    )

    transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    proposal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_reference: Mapped[str | None] = mapped_column(String(64))


class AuditEvent(Base):
    """Append-only trail. The app role may only INSERT/SELECT (no updated_at by design)."""

    __tablename__ = "audit_events"
    append_only = True

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)  # user | system | agent
    actor_id: Mapped[str | None] = mapped_column(String(64))
    event: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")  # redacted


class DomainEvent(TenantOwned, Base):
    """Outbox for the in-process event bus (subscribers: notifications, metrics)."""

    __tablename__ = "domain_events"

    event: Mapped[str] = mapped_column(String(64), nullable=False)  # e.g. refund.succeeded
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LlmUsage(TenantOwned, Base):
    """One row per (agent run, role, provider, model): counters from the run's RunBudget (S9.2).
    Numbers and labels only: never a prompt, a reply or a message. Money is integer
    micro-paise (1 paise = 1,000,000), an ESTIMATE from the settings price table."""

    __tablename__ = "llm_usage"
    __table_args__ = (
        CheckConstraint("outcome IN ('ok', 'error', 'fallback_used')", name="ck_llm_usage_outcome"),
        CheckConstraint(
            "calls >= 0 AND input_tokens >= 0 AND output_tokens >= 0 AND failures >= 0 "
            "AND latency_ms >= 0 AND estimated_cost_micro_paise >= 0",
            name="ck_llm_usage_counters",
        ),
        Index("ix_llm_usage_tenant_run", "tenant_id", "run_id"),
    )

    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # workflow run, no FK
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # main | classifier
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    model: Mapped[str] = mapped_column(String(80), nullable=False)
    calls: Mapped[int] = mapped_column(Integer, nullable=False)  # provider requests sent
    input_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False)
    output_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False)
    estimated_cost_micro_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    failures: Mapped[int] = mapped_column(Integer, nullable=False)
    latency_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)  # summed over calls
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    error_class: Mapped[str | None] = mapped_column(String(80))  # exception class name only


class JobRun(TenantOwned, Base):
    """One background job execution for one tenant (S9.2). Counts are integers only and the
    error is the exception class name: no personal content."""

    __tablename__ = "job_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'ok', 'failed', 'skipped')", name="ck_job_runs_status"
        ),
        Index("ix_job_runs_tenant_job_started", "tenant_id", "job", "started_at"),
    )

    job: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    counts: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    error_class: Mapped[str | None] = mapped_column(String(80))


class PlatformJobRun(Base):
    """One platform-level job execution (S9.3): no tenant, so no tenant_id and no RLS. Also the
    scheduler's own record of skipped runs. Same rules as job_runs: integers and a class name."""

    __tablename__ = "platform_job_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'ok', 'failed', 'skipped')", name="ck_platform_job_runs_status"
        ),
        Index("ix_platform_job_runs_job_started", "job", "started_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    counts: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    error_class: Mapped[str | None] = mapped_column(String(80))


# --- Policies (PROJECT.md section 11) ----------------------------------------------------


class PolicyDocument(TenantOwned, Base):
    """One version of one policy. Scope: org (no brand/location), a brand, or a location."""

    __tablename__ = "policy_documents"
    __table_args__ = (
        CheckConstraint(
            "(retention_hold IS NULL OR (source_type='pdf' AND purged_at IS NULL "
            "AND retention_hold IN ('legal','investigation'))) AND "
            "((retired_at IS NULL AND purge_due_at IS NULL AND purged_at IS NULL AND "
            "(retirement_reason IS NULL OR (source_type='pdf' AND status='revoked' "
            "AND retirement_reason='quarantined'))) OR "
            "(source_type='pdf' AND status='revoked' AND retired_at IS NOT NULL AND "
            "retirement_reason IS NOT NULL AND retirement_reason IN "
            "('expired','draft_expired','revoked','superseded') AND purge_due_at IS NOT NULL AND "
            "purge_due_at BETWEEN retired_at + interval '24 hours' AND "
            "retired_at + interval '720 hours' AND "
            "(purged_at IS NULL OR purged_at>=purge_due_at)))",
            name="ck_pdf_retirement",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_policy_documents_tenant_id"),
        UniqueConstraint("tenant_id", "doc_key", name="uq_policy_documents_key"),
        ForeignKeyConstraint(["tenant_id", "brand_id"], ["brands.tenant_id", "brands.id"]),
        ForeignKeyConstraint(["tenant_id", "location_id"], ["locations.tenant_id", "locations.id"]),
        _fk("uploaded_by", "users"),
        _fk("reviewed_by", "users"),
        CheckConstraint(
            "(reviewed_by IS NULL AND reviewed_at IS NULL AND category IS NULL "
            "AND public_passage IS NULL AND review_binding IS NULL "
            "AND (status <> 'published' OR review_manifest IS NULL)) OR "
            "(source_type = 'pdf' AND status <> 'draft' AND review_manifest IS NOT NULL "
            "AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL "
            "AND category IS NOT NULL AND category IN ('policy','sop','catalogue') "
            "AND review_binding IS NOT NULL)",
            name="ck_policy_review_complete",
        ),
        CheckConstraint("brand_id IS NULL OR location_id IS NULL", name="ck_policy_one_scope"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from", name="ck_policy_window"
        ),
        CheckConstraint(
            "status IN ('draft', 'published', 'revoked')", name="ck_policy_document_status"
        ),
        CheckConstraint(
            "source_type IN ('markdown', 'pdf')", name="ck_policy_document_source_type"
        ),
    )

    doc_key: Mapped[str] = mapped_column(String(100), nullable=False)  # e.g. late_delivery_v3
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    topic: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    brand_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    location_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date)
    source_uri: Mapped[str] = mapped_column(String(300), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_type: Mapped[str] = mapped_column(String(16), nullable=False, server_default="markdown")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="published")
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    page_count: Mapped[int | None] = mapped_column(Integer)
    # NULL for Markdown and pre-review PDFs. Never infer a public audience from publication.
    review_manifest: Mapped[str | None] = mapped_column(String(64))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    category: Mapped[str | None] = mapped_column(String(16))
    public_passage: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    review_binding: Mapped[str | None] = mapped_column(String(64))
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retirement_reason: Mapped[str | None] = mapped_column(String(16))
    purge_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retention_hold: Mapped[str | None] = mapped_column(String(16))
    purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PolicyChunk(TenantOwned, Base):
    """One section of a policy with its embedding. Content is untrusted (hard rule 9)."""

    __tablename__ = "policy_chunks"
    __table_args__ = (
        UniqueConstraint("tenant_id", "section_ref", name="uq_policy_chunks_ref"),
        ForeignKeyConstraint(
            ["tenant_id", "document_id"],
            ["policy_documents.tenant_id", "policy_documents.id"],
            ondelete="CASCADE",
        ),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    section_ref: Mapped[str] = mapped_column(String(120), nullable=False)  # late_delivery_v3#2.1
    heading: Mapped[str] = mapped_column(String(300), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMS), nullable=False)
    meta: Mapped[dict] = mapped_column("metadata", JSONB, nullable=False, server_default="{}")


# --- Growth (PROJECT.md section 17) ----------------------------------------------------


class Signal(TenantOwned, Base):
    """A flagged metric drop at one location. Rates are basis points (integers, no floats)."""

    __tablename__ = "signals"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_signals_tenant_id"),
        # One signal per location, metric and recent window: re-running the job is a no-op.
        UniqueConstraint(
            "tenant_id", "location_id", "metric", "recent_end", name="uq_signals_window"
        ),
        _fk("location_id", "locations"),
        CheckConstraint("status IN ('open', 'actioned', 'dismissed')", name="ck_signals_status"),
    )

    location_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    metric: Mapped[str] = mapped_column(String(32), nullable=False)
    baseline_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recent_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recent_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    baseline_bp: Mapped[int] = mapped_column(Integer, nullable=False)
    recent_bp: Mapped[int] = mapped_column(Integer, nullable=False)
    baseline_n: Mapped[int] = mapped_column(Integer, nullable=False)
    recent_n: Mapped[int] = mapped_column(Integer, nullable=False)
    drop_bp: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="open")
    diagnosis: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    diagnosis_source: Mapped[str] = mapped_column(String(16), nullable=False)  # template | llm


CAMPAIGN_STATUSES = (
    "('pending_approval', 'approved', 'executing', 'sent', 'rejected', 'expired', 'measured')"
)


class Campaign(TenantOwned, Base):
    """A win-back proposal bound to a payload hash. The hash covers the signal, location, params
    and the exact audience (treatment + holdout ids), so an approval can't be replayed against
    a different audience or offer. Only `status` and `sent_at` change after creation."""

    __tablename__ = "campaigns"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_campaigns_tenant_id"),
        UniqueConstraint("tenant_id", "id", "payload_hash", name="uq_campaigns_id_hash"),
        UniqueConstraint("tenant_id", "signal_id", name="uq_campaigns_one_per_signal"),
        _fk("signal_id", "signals"),
        _fk("location_id", "locations"),
        _fk("created_by", "users"),
        CheckConstraint("payload_hash ~ '^[0-9a-f]{64}$'", name="ck_campaigns_hash"),
        CheckConstraint(f"status IN {CAMPAIGN_STATUSES}", name="ck_campaigns_status"),
        CheckConstraint("budget_paise >= 0", name="ck_campaigns_budget"),
    )

    signal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    location_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    params: Mapped[dict] = mapped_column(JSONB, nullable=False)
    audience_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    budget_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CampaignMember(TenantOwned, Base):
    """One audience member, assigned to treatment or holdout when the proposal is made."""

    __tablename__ = "campaign_members"
    __table_args__ = (
        UniqueConstraint("tenant_id", "campaign_id", "customer_id", name="uq_campaign_member"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_campaign_member_key"),
        _fk("campaign_id", "campaigns", ondelete="CASCADE"),
        _fk("customer_id", "customers"),
        CheckConstraint("arm IN ('treatment', 'holdout')", name="ck_campaign_members_arm"),
        CheckConstraint(
            "send_status IN ('pending', 'submitted', 'processing', 'succeeded', 'failed', "
            "'unknown', 'skipped')",
            name="ck_campaign_members_send_status",
        ),
        # Holdout members are never contacted.
        CheckConstraint(
            "arm = 'treatment' OR send_status = 'pending'", name="ck_campaign_members_holdout"
        ),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    arm: Mapped[str] = mapped_column(String(10), nullable=False)
    send_status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="pending")
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    provider_reference: Mapped[str | None] = mapped_column(String(120))
    # Set when the executor claims the member for sending (migration 0029); the send-time
    # frequency cap counts from here. `skipped` members carry a reason code instead.
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    skip_reason: Mapped[str | None] = mapped_column(String(32))


class CampaignApproval(TenantOwned, Base):
    """One decision per (campaign, user), bound to the hash that user saw. Never edited."""

    __tablename__ = "campaign_approvals"
    __table_args__ = (
        UniqueConstraint("tenant_id", "campaign_id", "decided_by", name="uq_campaign_approver"),
        ForeignKeyConstraint(
            ["tenant_id", "campaign_id", "payload_hash"],
            ["campaigns.tenant_id", "campaigns.id", "campaigns.payload_hash"],
            ondelete="CASCADE",
        ),
        _fk("decided_by", "users"),
        CheckConstraint("decision IN ('approved', 'rejected')", name="ck_campaign_approvals_dec"),
        CheckConstraint("expires_at > decided_at", name="ck_campaign_approvals_expiry"),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    decided_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    role: Mapped[str] = mapped_column(String(24), nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PlaybookEntry(TenantOwned, Base):
    """What a measured campaign taught us: one row per campaign."""

    __tablename__ = "playbook_entries"
    __table_args__ = (
        UniqueConstraint("tenant_id", "campaign_id", name="uq_playbook_one_per_campaign"),
        _fk("campaign_id", "campaigns", ondelete="CASCADE"),
        _fk("location_id", "locations"),
        CheckConstraint(
            "verdict IN ('worked', 'did_not_work', 'inconclusive')", name="ck_playbook_verdict"
        ),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    location_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    verdict: Mapped[str] = mapped_column(String(16), nullable=False)
    treatment_n: Mapped[int] = mapped_column(Integer, nullable=False)
    treatment_repeat: Mapped[int] = mapped_column(Integer, nullable=False)
    holdout_n: Mapped[int] = mapped_column(Integer, nullable=False)
    holdout_repeat: Mapped[int] = mapped_column(Integer, nullable=False)
    uplift_bp: Mapped[int] = mapped_column(Integer, nullable=False)
    confidence_note: Mapped[str] = mapped_column(Text, nullable=False)
    lesson: Mapped[str] = mapped_column(Text, nullable=False)


class ManualSpend(TenantOwned, Base):
    """S11.3b: ad spend on a channel the platform cannot see (an aggregator), typed in by hand.
    Append-only (the app role cannot update or delete it) and never verified."""

    __tablename__ = "growth_manual_spend"
    __table_args__ = (
        _fk("entered_by", "users"),
        CheckConstraint("amount_paise > 0", name="ck_growth_manual_spend_amount"),
        CheckConstraint("period_end >= period_start", name="ck_growth_manual_spend_period"),
        # S25.10: one saved form is one entry. Entries without a key are not limited.
        Index(
            "uq_growth_manual_spend_key",
            "tenant_id",
            "entered_by",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    entered_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ChannelRequest(TenantOwned, Base):
    """S23.C2: an HQ owner's "we use this" request for a channel in the tenant's catalogue.
    Append-only for the app role. Only the platform owner reads the list (through the
    platform_channel_requests_v view); nothing is sent anywhere."""

    __tablename__ = "channel_requests"
    __table_args__ = (
        _fk("created_by", "users"),
        CheckConstraint(
            "contact_email IS NOT NULL OR contact_phone IS NOT NULL",
            name="ck_channel_requests_contact",
        ),
        CheckConstraint("char_length(note) <= 500", name="ck_channel_requests_note"),
        # One request per channel per business day (S23.C2 abuse limit).
        UniqueConstraint("tenant_id", "channel_key", "request_day", name="uq_channel_requests_day"),
    )

    channel_key: Mapped[str] = mapped_column(String(32), nullable=False)
    contact_name: Mapped[str] = mapped_column(String(120), nullable=False)
    contact_email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    note: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    request_day: Mapped[date] = mapped_column(Date, nullable=False)  # tenant's local date
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)


class PartnerEndpoint(TenantOwned, Base):
    """S24: a SIMULATED delivery-partner webhook endpoint (migration 0042). The app role may only
    read it; the dev seed writes it as the maintenance role. The signing secret is never stored:
    it is derived from the server secret and this id (app/core/partner_webhooks.py). The
    receiver finds the tenant through partner_endpoint_lookup(), a SECURITY DEFINER function."""

    __tablename__ = "partner_endpoints"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_partner_endpoints_tenant_id"),
        UniqueConstraint(
            "tenant_id", "source_key", "location_id", name="uq_partner_endpoints_source_location"
        ),
        _fk("location_id", "locations"),
    )

    source_key: Mapped[str] = mapped_column(String(32), nullable=False)
    location_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    label: Mapped[str] = mapped_column(String(80), nullable=False)
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


PARTNER_EVENT_STATUSES = ("applied", "duplicate", "ignored", "rejected", "invalid")


class PartnerEvent(TenantOwned, Base):
    """S24: every request a known simulated endpoint received, with its outcome. Append-only for
    the app role. The event key (tenant, endpoint, event_id) is unique for the first outcome
    (applied or ignored); a later copy is logged as `duplicate`. Rejected and invalid requests
    keep event_id NULL (their body is not trusted), so they can never block a later valid event.
    `summary` is redacted: no names or phones, free text truncated."""

    __tablename__ = "partner_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "endpoint_id"],
            ["partner_endpoints.tenant_id", "partner_endpoints.id"],
        ),
        CheckConstraint(
            "status IN ('applied', 'duplicate', 'ignored', 'rejected', 'invalid')",
            name="ck_partner_events_status",
        ),
        CheckConstraint(
            "(status IN ('applied', 'duplicate', 'ignored')) = (event_id IS NOT NULL)",
            name="ck_partner_events_event_id",
        ),
        Index(
            "uq_partner_events_event",
            "tenant_id",
            "endpoint_id",
            "event_id",
            unique=True,
            postgresql_where=text("status IN ('applied', 'ignored')"),
        ),
        Index("ix_partner_events_tenant_received", "tenant_id", "received_at"),
    )

    endpoint_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    event_id: Mapped[str | None] = mapped_column(String(80))
    type: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(40))
    order_ref: Mapped[str | None] = mapped_column(String(64))
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    summary: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")


# Loaded from tenant folders (the loader syncs these and only these).
CONFIG_MODELS = [
    Organization,
    Brand,
    Location,
    LocationBrand,
    User,
    Membership,
    MembershipBrand,
    MembershipLocation,
    TenantSetting,
    FeatureFlag,
    CatalogueItem,
]
# Generated history / live operational data.
COMMERCE_MODELS = [
    Customer,
    Transaction,
    LineItem,
    Payment,
    Fulfilment,
    Ticket,
    TicketMessage,
    Consent,
    ConsentEvent,
    DataRequest,
    ErasureNotice,
]
# Cases, proposals, approvals, executions and the refund ledger: they reference commerce rows,
# so reseeding history (dev only) clears them first.
ENGINE_MODELS = [
    Case,
    WorkflowRun,
    ActionProposal,
    Approval,
    Execution,
    Verification,
    RefundOperation,
    DomainEvent,
    LlmUsage,
    JobRun,
]
# Auth bookkeeping (lockout counters); not config, not history.
AUTH_MODELS = [LoginFailure]
# Append-only; never deleted by reseed or the loader (no app-role DELETE privilege).
APPEND_ONLY_MODELS = [AuditEvent]
# Policy documents + chunks (written by app/rag/ingest.py, not the tenant loader).
POLICY_MODELS = [PolicyDocument, PolicyChunk]
# Growth tables reference commerce rows (customers, locations): reseeding clears them first.
GROWTH_MODELS = [
    Signal,
    Campaign,
    CampaignMember,
    CampaignApproval,
    PlaybookEntry,
    ManualSpend,
]
# Requests a tenant sends to the platform owner (S23.C2); reseeding history keeps them.
REQUEST_MODELS = [ChannelRequest]
# Simulated partner endpoints and their event log (S24); reseeding history keeps them.
PARTNER_MODELS = [PartnerEndpoint, PartnerEvent]
# Parents before children: cleanup code deletes in reverse order.
TENANT_MODELS = (
    CONFIG_MODELS
    + REQUEST_MODELS
    + PARTNER_MODELS
    + AUTH_MODELS
    + POLICY_MODELS
    + COMMERCE_MODELS
    + ENGINE_MODELS
    + GROWTH_MODELS
    + APPEND_ONLY_MODELS
)
TENANT_TABLES = [m.__tablename__ for m in TENANT_MODELS]
