"""S24: simulated delivery-partner webhooks. Pure parts only: no database, no clock, no network.

Everything here is a simulation and labelled so: no real partner calls these endpoints and none is
claimed. What it shows is the shape of a safe receiver:

- signing: the partner signs `f"{timestamp}.{raw_body}"` with HMAC-SHA256 and a per-endpoint
  secret, sent as `X-RD-Signature: sha256=<hex>`.
- the secret is never stored: it is derived from the server's JWT secret and the endpoint id
  (`derive_secret`), and it exists only in dev and test (`SECRET_ENVS`).
- replay protection: a timestamp more than `MAX_SKEW_SECONDS` away from now is refused.
- a strict event schema (`parse_event`): extra fields are refused, money is integer paise.
- a redacted summary for the event log (`event_summary`): no names or phone numbers, and
  complaint text is truncated after redaction.
- scenario builders for the demo (`build_scenario_event`), fed only with data the caller read.
"""

import hashlib
import hmac
import json
import random
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    TypeAdapter,
    ValidationError,
    model_validator,
)

SECRET_ENVS = frozenset({"dev", "test"})  # the only environments where a secret exists
MAX_SKEW_SECONDS = 300
MAX_BODY_BYTES = 32 * 1024
SIGNATURE_PREFIX = "sha256="
SECRET_CONTEXT = "partner-sim:"
HEADER_ENDPOINT = "x-rd-endpoint"
HEADER_TIMESTAMP = "x-rd-timestamp"
HEADER_SIGNATURE = "x-rd-signature"
SUMMARY_TEXT_CHARS = 140
SOURCE_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")

EventType = Literal["order.placed", "order.delivered", "order.cancelled", "complaint.raised"]
EVENT_TYPES: tuple[str, ...] = EventType.__args__  # type: ignore[attr-defined]
# Rejection reasons logged for a known endpoint (an unknown endpoint is never logged).
REJECT_REASONS = ("bad_signature", "stale_timestamp", "source_mismatch")
Scenario = Literal[
    "new_order",
    "late_delivery",
    "on_time_delivery",
    "cancel",
    "complaint",
    "replay_last",
    "bad_signature",
]
SCENARIOS: tuple[str, ...] = Scenario.__args__  # type: ignore[attr-defined]


# --- signing -----------------------------------------------------------------------------------


def secret_available(app_env: str) -> bool:
    return app_env in SECRET_ENVS


def derive_secret(server_secret: str, endpoint_id: uuid.UUID) -> str:
    """The endpoint's signing secret: HMAC-SHA256(server secret, "partner-sim:" + endpoint id),
    hex. Never stored; anyone holding the server secret can recompute it, which is acceptable
    only because it exists in dev and test alone (callers check `secret_available`)."""
    msg = f"{SECRET_CONTEXT}{endpoint_id}".encode()
    return hmac.new(server_secret.encode(), msg, hashlib.sha256).hexdigest()


def sign(secret: str, timestamp: int, raw_body: bytes) -> str:
    """`sha256=` + hex HMAC-SHA256(secret, f"{timestamp}." + raw body bytes)."""
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + raw_body, hashlib.sha256)
    return SIGNATURE_PREFIX + mac.hexdigest()


def signature_valid(secret: str, timestamp: int, raw_body: bytes, signature: str) -> bool:
    return hmac.compare_digest(sign(secret, timestamp, raw_body), signature)


def timestamp_fresh(timestamp: int, now_unix: int, max_skew: int = MAX_SKEW_SECONDS) -> bool:
    """Within max_skew seconds either side of now: a future timestamp is as suspect as an old
    one."""
    return abs(now_unix - timestamp) <= max_skew


@dataclass(frozen=True)
class SignedHeaders:
    endpoint_id: uuid.UUID
    timestamp: int
    signature: str


_SIGNATURE_RE = re.compile(r"^sha256=[0-9a-f]{64}$")
_TIMESTAMP_RE = re.compile(r"^[0-9]{1,12}$")


def read_headers(headers: Mapping[str, str]) -> SignedHeaders | None:
    """The three signing headers, or None when any is missing or malformed. Header names are
    matched case-insensitively. A None result is answered with the uniform 401."""
    lower = {k.lower(): v for k, v in headers.items()}
    raw_endpoint = lower.get(HEADER_ENDPOINT, "").strip()
    raw_ts = lower.get(HEADER_TIMESTAMP, "").strip()
    raw_sig = lower.get(HEADER_SIGNATURE, "").strip()
    if not (_TIMESTAMP_RE.match(raw_ts) and _SIGNATURE_RE.match(raw_sig)):
        return None
    try:
        endpoint_id = uuid.UUID(raw_endpoint)
    except ValueError:
        return None
    return SignedHeaders(endpoint_id, int(raw_ts), raw_sig)


def signed_headers(endpoint_id: uuid.UUID, secret: str, timestamp: int, raw: bytes) -> dict:
    """The headers a partner would send with this body."""
    return {
        "X-RD-Endpoint": str(endpoint_id),
        "X-RD-Timestamp": str(timestamp),
        "X-RD-Signature": sign(secret, timestamp, raw),
    }


# --- event schema ------------------------------------------------------------------------------

_REF = r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$"
_EVENT_ID = r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,79}$"
_SLUG = r"^[a-z][a-z0-9_]{0,39}$"
Paise = Annotated[StrictInt, Field(ge=0, le=10**9)]
# Control characters (C0, DEL, C1). Only complaint text may keep line breaks (\n, \r).
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_CONTROL_EXCEPT_BREAKS = re.compile(r"[\x00-\x09\x0b\x0c\x0e-\x1f\x7f-\x9f]")


def _no_control(v: str) -> str:
    if _CONTROL.search(v):
        raise ValueError("must not contain control characters")
    return v


def _no_control_but_breaks(v: str) -> str:
    if _CONTROL_EXCEPT_BREAKS.search(v):
        raise ValueError("must not contain control characters")
    return v


Line = Annotated[str, AfterValidator(_no_control)]
MultiLine = Annotated[str, AfterValidator(_no_control_but_breaks)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Item(_Strict):
    sku: Line = Field(min_length=1, max_length=64)
    name: Line = Field(min_length=1, max_length=200)
    qty: Annotated[StrictInt, Field(ge=1, le=50)]
    unit_paise: Paise


class PlacedOrder(_Strict):
    ref: str = Field(pattern=_REF)
    customer_ref: Line = Field(min_length=1, max_length=64)
    items: list[Item] = Field(min_length=1, max_length=30)
    total_paise: Paise
    promised_at: AwareDatetime

    @model_validator(mode="after")
    def _total_matches_items(self) -> "PlacedOrder":
        if sum(i.qty * i.unit_paise for i in self.items) != self.total_paise:
            raise ValueError("total_paise must equal the sum of qty x unit_paise")
        return self


class DeliveredOrder(_Strict):
    ref: str = Field(pattern=_REF)
    delivered_at: AwareDatetime


class CancelledOrder(_Strict):
    ref: str = Field(pattern=_REF)
    reason: Line = Field(min_length=1, max_length=200)


class ComplaintOrder(_Strict):
    ref: str = Field(pattern=_REF)
    category: str = Field(pattern=_SLUG)
    text: MultiLine = Field(min_length=1, max_length=500)


class _Event(_Strict):
    event_id: str = Field(pattern=_EVENT_ID)
    occurred_at: AwareDatetime


class OrderPlaced(_Event):
    type: Literal["order.placed"]
    order: PlacedOrder

    @model_validator(mode="after")
    def _promise_after_placing(self) -> "OrderPlaced":
        if self.order.promised_at < self.occurred_at:
            raise ValueError("promised_at must not be before occurred_at")
        return self


class OrderDelivered(_Event):
    type: Literal["order.delivered"]
    order: DeliveredOrder


class OrderCancelled(_Event):
    type: Literal["order.cancelled"]
    order: CancelledOrder


class ComplaintRaised(_Event):
    type: Literal["complaint.raised"]
    order: ComplaintOrder


PartnerEvent = Annotated[
    OrderPlaced | OrderDelivered | OrderCancelled | ComplaintRaised, Field(discriminator="type")
]
_ADAPTER: TypeAdapter[PartnerEvent] = TypeAdapter(PartnerEvent)


class InvalidEvent(ValueError):
    """The signed body is not a valid event. No detail goes back to the caller."""


def parse_event(raw: bytes) -> OrderPlaced | OrderDelivered | OrderCancelled | ComplaintRaised:
    if len(raw) > MAX_BODY_BYTES:
        raise InvalidEvent("body too large")
    try:
        return _ADAPTER.validate_json(raw)
    except ValidationError as exc:
        raise InvalidEvent(f"{exc.error_count()} schema errors") from None


# --- redaction ---------------------------------------------------------------------------------

_EMAIL = re.compile(r"[^\s@]+@[^\s@]+")
# Phone-like digit runs, with spaces, dots, dashes or brackets between digits. Names inside
# free text are NOT removed: the summary keeps only short, truncated text.
_DIGITS = re.compile(r"\+?\d[\d\s().-]{5,}\d")


def redact_text(text: str, limit: int = SUMMARY_TEXT_CHARS) -> str:
    """Emails and digit runs that look like phone numbers become [redacted]; then truncated."""
    clean = _DIGITS.sub("[redacted]", _EMAIL.sub("[redacted]", text))
    clean = " ".join(clean.split())
    return clean if len(clean) <= limit else clean[: limit - 1] + "\u2026"


def event_summary(event) -> dict:
    """What the event log keeps: counts, money, times and codes; never a customer's name or
    phone. Free text (a cancel reason, a complaint) is redacted and truncated."""
    o = event.order
    if isinstance(event, OrderPlaced):
        return {
            "item_count": sum(i.qty for i in o.items),
            "total_paise": o.total_paise,
            "promised_at": o.promised_at.isoformat(),
        }
    if isinstance(event, OrderDelivered):
        return {"delivered_at": o.delivered_at.isoformat()}
    if isinstance(event, OrderCancelled):
        return {"reason": redact_text(o.reason, 80)}
    return {"category": o.category, "text": redact_text(o.text)}


# --- scenario builders (demo) ------------------------------------------------------------------

PROMISE_MINUTES = 30
PLACED_MINUTES_AGO = 70  # so a late delivery "now" is 40 minutes past the promise
LATE_BY_MINUTES = 40
EARLY_BY_MINUTES = 4
FOLLOW_UP_SCENARIOS = frozenset({"late_delivery", "on_time_delivery", "cancel", "complaint"})
COMPLAINT_TEXTS = (
    ("late_delivery", "Order arrived much later than the app said. Food was cold."),
    ("missing_items", "One item from the order was not in the bag."),
    ("wrong_item", "Received a different item from the one ordered."),
)


@dataclass(frozen=True)
class CatalogueLine:
    sku: str
    name: str
    unit_paise: int


@dataclass(frozen=True)
class TargetOrder:
    ref: str
    placed_at: datetime
    promised_at: datetime


def _event_id(rng: random.Random) -> str:
    return f"evt_{rng.getrandbits(64):016x}"


def new_order_ref(source_key: str, rng: random.Random) -> str:
    return f"SIM-{source_key[:6].upper()}-{rng.getrandbits(32):08X}"


def build_scenario_event(
    scenario: str,
    *,
    source_key: str,
    now: datetime,
    rng: random.Random,
    customer_ref: str | None = None,
    catalogue: Sequence[CatalogueLine] = (),
    target: TargetOrder | None = None,
) -> dict:
    """A realistic synthetic event for one demo scenario, as a JSON-ready dict.

    new_order (and bad_signature, which sends a new order with a wrong signature) needs a
    customer_ref and catalogue lines. Follow-ups use the target order; without one they name an
    order nobody has, and the receiver answers `ignored` (unknown order), which is honest."""
    if scenario in ("new_order", "bad_signature"):
        if customer_ref is None or not catalogue:
            raise ValueError("a new order needs a customer and catalogue items")
        placed = now - timedelta(minutes=PLACED_MINUTES_AGO)
        picks = rng.sample(list(catalogue), k=min(len(catalogue), rng.randint(1, 3)))
        items = [
            {"sku": c.sku, "name": c.name, "qty": rng.randint(1, 2), "unit_paise": c.unit_paise}
            for c in picks
        ]
        return {
            "event_id": _event_id(rng),
            "type": "order.placed",
            "occurred_at": placed.isoformat(),
            "order": {
                "ref": new_order_ref(source_key, rng),
                "customer_ref": customer_ref,
                "items": items,
                "total_paise": sum(i["qty"] * i["unit_paise"] for i in items),
                "promised_at": (placed + timedelta(minutes=PROMISE_MINUTES)).isoformat(),
            },
        }
    if scenario not in FOLLOW_UP_SCENARIOS:
        raise ValueError(f"no event to build for {scenario}")
    ref = target.ref if target else new_order_ref(source_key, rng)
    if scenario in ("late_delivery", "on_time_delivery"):
        if target is None:
            at = now
        elif scenario == "late_delivery":
            at = target.promised_at + timedelta(minutes=LATE_BY_MINUTES)
        else:
            at = max(
                target.promised_at - timedelta(minutes=EARLY_BY_MINUTES),
                target.placed_at + timedelta(minutes=1),
            )
        return {
            "event_id": _event_id(rng),
            "type": "order.delivered",
            "occurred_at": at.isoformat(),
            "order": {"ref": ref, "delivered_at": at.isoformat()},
        }
    if scenario == "cancel":
        return {
            "event_id": _event_id(rng),
            "type": "order.cancelled",
            "occurred_at": now.isoformat(),
            "order": {"ref": ref, "reason": "Customer cancelled in the partner app"},
        }
    category, text = rng.choice(COMPLAINT_TEXTS)
    return {
        "event_id": _event_id(rng),
        "type": "complaint.raised",
        "occurred_at": now.isoformat(),
        "order": {"ref": ref, "category": category, "text": text},
    }


def encode(event: dict) -> bytes:
    """Compact, stable JSON bytes: what gets signed is exactly what gets sent."""
    return json.dumps(event, separators=(",", ":"), sort_keys=True).encode()


def sent_summary(
    event: dict, *, endpoint_id: uuid.UUID, source_key: str, scenario: str, signature: str
) -> dict:
    """The `sent` block the simulator returns: what was sent, without the customer reference."""
    return {
        "scenario": scenario,
        "endpoint_id": str(endpoint_id),
        "source_key": source_key,
        "event_id": event.get("event_id"),
        "type": event.get("type"),
        "order_ref": (event.get("order") or {}).get("ref"),
        "occurred_at": event.get("occurred_at"),
        "signature": signature,  # "valid" | "invalid"
    }
