"""Engine and tenant-scoped sessions.

The tenant is set with set_config(..., is_local=true), so it lives only for the current
transaction. Neon's pooled endpoint (PgBouncer, transaction mode) hands connections to other
clients between transactions; a session-level SET could leak one tenant into another request.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from app.config import get_settings


@lru_cache
def get_engine(url: str | None = None) -> Engine:
    url = url or get_settings().database_url
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    return create_engine(url, **ENGINE_OPTIONS)


# Neon suspends idle computes and its pooler drops long-lived connections: test each connection
# on checkout and replace any older than 2 minutes.
ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 120}


@contextmanager
def tenant_session(tenant_id: uuid.UUID, engine: Engine | None = None) -> Iterator[Session]:
    """One transaction scoped to tenant_id. tenant_id must come from the auth context only."""
    if not isinstance(tenant_id, uuid.UUID):
        raise TypeError("tenant_id must be a UUID from the auth context")
    with Session(engine or get_engine()) as session, session.begin():
        session.execute(
            text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
            {"tenant_id": str(tenant_id)},
        )
        yield session


@contextmanager
def read_only_tenant_session(
    tenant_id: uuid.UUID, engine: Engine | None = None
) -> Iterator[Session]:
    """Like tenant_session, but the transaction is READ ONLY and always rolled back, so any
    write raises in Postgres itself. For reports and checks (scripts/demo_check.py).

    Never call commit() inside the block: that ends the read-only transaction, and the next
    one is read-write with no tenant set. Callers only read."""
    if not isinstance(tenant_id, uuid.UUID):
        raise TypeError("tenant_id must be a UUID from the auth context")
    with Session(engine or get_engine()) as session:
        try:
            # First statement of the transaction (the session autobegins on it).
            session.execute(text("SET TRANSACTION READ ONLY"))
            session.execute(
                text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
                {"tenant_id": str(tenant_id)},
            )
            if session.scalar(text("SHOW transaction_read_only")) != "on":
                raise RuntimeError("transaction is not read-only")
            yield session
        finally:
            session.rollback()
