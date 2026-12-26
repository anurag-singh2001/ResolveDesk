"""Simulated delivery-partner webhooks from a terminal (Sprint 24 demo).

    uv run python -m scripts.simulate_partner --tenant <slug> [--scenario all] [--source KEY]

It plays a delivery partner against a local API (default http://localhost:8000): it logs in as
the business's demo HQ user, reads `GET /admin/partner-endpoints` for the test endpoint and its
signing secret (dev/test servers only), then signs each event and POSTs it over HTTP to
`/webhooks/partners/{source}`, exactly as a partner would. `--scenario all` runs the story:
new order, late delivery, complaint, the same event again (expect duplicate) and a bad signature
(expect rejected). Exit code 1 when any step answers differently from what the story expects.

Everything is simulated: no real partner is called and nothing claims to be one. Signing uses
only the standard library, so the scheme can be read here in a few lines:

    X-RD-Signature: "sha256=" + hex HMAC-SHA256(secret, f"{timestamp}." + raw body)

It prints step results only: no secret, password, token or customer reference.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import random
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from app.core.tenant_config import TENANTS_DIR, load_tenant

DEFAULT_API = "http://localhost:8000"
# The simulator gives customers refs C000000, C000001, ...; the first ones are the demo logins.
DEFAULT_CUSTOMER_REF = "C000000"
SIGNATURE_PREFIX = "sha256="

# Story timing: the order was placed in the past, so every follow-up is in the past too.
PLACED_MINUTES_AGO = 80
PROMISE_MINUTES = 35
LATE_BY_MINUTES = 30
EARLY_BY_MINUTES = 5

SCENARIOS = (
    "new_order",
    "late_delivery",
    "on_time_delivery",
    "cancel",
    "complaint",
    "replay_last",
    "bad_signature",
)
STORY = ("new_order", "late_delivery", "complaint", "replay_last", "bad_signature")
# What the receiver should answer for each scenario in the story.
EXPECTED = {
    "new_order": "applied",
    "late_delivery": "applied",
    "on_time_delivery": "applied",
    "cancel": "applied",
    "complaint": "applied",
    "replay_last": "duplicate",
    "bad_signature": "rejected",
}
LABELS = {
    "new_order": "New order",
    "late_delivery": "Late delivery",
    "on_time_delivery": "On-time delivery",
    "cancel": "Cancel order",
    "complaint": "Complaint",
    "replay_last": "Same event again",
    "bad_signature": "Bad signature",
}


# --- signing ---------------------------------------------------------------------------------


def sign(secret: str, timestamp: int, raw_body: bytes) -> str:
    """`sha256=` + hex HMAC-SHA256(secret, f"{timestamp}." + raw body bytes)."""
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + raw_body, hashlib.sha256)
    return SIGNATURE_PREFIX + mac.hexdigest()


def signed_headers(
    endpoint_id: str, secret: str, timestamp: int, raw_body: bytes
) -> dict[str, str]:
    """The headers a partner sends with this exact body."""
    return {
        "Content-Type": "application/json",
        "X-RD-Endpoint": endpoint_id,
        "X-RD-Timestamp": str(timestamp),
        "X-RD-Signature": sign(secret, timestamp, raw_body),
    }


def encode(event: dict) -> bytes:
    """Compact, stable JSON: what is signed is exactly what is sent."""
    return json.dumps(event, separators=(",", ":"), sort_keys=True).encode()


# --- scenario payloads -----------------------------------------------------------------------


@dataclass(frozen=True)
class CatalogueLine:
    sku: str
    name: str
    unit_paise: int


@dataclass(frozen=True)
class PlacedOrder:
    ref: str
    placed_at: datetime
    promised_at: datetime


def event_id(rng: random.Random) -> str:
    return f"evt_{rng.getrandbits(64):016x}"


def order_ref(source_key: str, rng: random.Random) -> str:
    return f"SIM-{source_key[:6].upper()}-{rng.getrandbits(32):08X}"


def build_new_order(
    *,
    source_key: str,
    customer_ref: str,
    catalogue: Sequence[CatalogueLine],
    now: datetime,
    rng: random.Random,
) -> tuple[dict, PlacedOrder]:
    """An `order.placed` event (1 to 3 catalogue items, total in paise) and the order it opens."""
    if not catalogue:
        raise ValueError("a new order needs catalogue items")
    placed = now - timedelta(minutes=PLACED_MINUTES_AGO)
    promised = placed + timedelta(minutes=PROMISE_MINUTES)
    picks = rng.sample(list(catalogue), k=min(len(catalogue), rng.randint(1, 3)))
    items = [
        {"sku": c.sku, "name": c.name, "qty": rng.randint(1, 2), "unit_paise": c.unit_paise}
        for c in picks
    ]
    ref = order_ref(source_key, rng)
    event = {
        "event_id": event_id(rng),
        "type": "order.placed",
        "occurred_at": placed.isoformat(),
        "order": {
            "ref": ref,
            "customer_ref": customer_ref,
            "items": items,
            "total_paise": sum(i["qty"] * i["unit_paise"] for i in items),
            "promised_at": promised.isoformat(),
        },
    }
    return event, PlacedOrder(ref, placed, promised)


def build_delivered(order: PlacedOrder, *, late: bool, rng: random.Random) -> dict:
    """`order.delivered`: late lands after the promise, on time just before it."""
    if late:
        at = order.promised_at + timedelta(minutes=LATE_BY_MINUTES)
    else:
        at = max(
            order.promised_at - timedelta(minutes=EARLY_BY_MINUTES),
            order.placed_at + timedelta(minutes=1),
        )
    return {
        "event_id": event_id(rng),
        "type": "order.delivered",
        "occurred_at": at.isoformat(),
        "order": {"ref": order.ref, "delivered_at": at.isoformat()},
    }


def build_cancelled(order: PlacedOrder, *, now: datetime, rng: random.Random) -> dict:
    return {
        "event_id": event_id(rng),
        "type": "order.cancelled",
        "occurred_at": now.isoformat(),
        "order": {"ref": order.ref, "reason": "Customer cancelled in the partner app"},
    }


def build_complaint(order: PlacedOrder, *, now: datetime, rng: random.Random) -> dict:
    return {
        "event_id": event_id(rng),
        "type": "complaint.raised",
        "occurred_at": now.isoformat(),
        "order": {
            "ref": order.ref,
            "category": "late_delivery",
            "text": "The order came half an hour late and the food was cold.",
        },
    }


# --- the story -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Endpoint:
    endpoint_id: str
    source_key: str
    label: str
    location_name: str
    secret: str


@dataclass
class StepResult:
    scenario: str
    http_status: int
    status: str
    reason: str | None
    event_id: str | None
    order_ref: str | None

    @property
    def expected(self) -> str:
        return EXPECTED[self.scenario]

    @property
    def ok(self) -> bool:
        return self.status == self.expected


@dataclass
class Sender:
    """Builds, signs and posts scenario events for one endpoint; remembers the story so far."""

    client: httpx.Client
    endpoint: Endpoint
    customer_ref: str
    catalogue: Sequence[CatalogueLine]
    rng: random.Random
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    order: PlacedOrder | None = None
    last_raw: bytes | None = None
    history: list[StepResult] = field(default_factory=list)

    def _post(self, raw: bytes, secret: str) -> httpx.Response:
        headers = signed_headers(self.endpoint.endpoint_id, secret, int(time.time()), raw)
        return self.client.post(
            f"/webhooks/partners/{self.endpoint.source_key}", content=raw, headers=headers
        )

    def _new_order(self) -> dict:
        event, self.order = build_new_order(
            source_key=self.endpoint.source_key,
            customer_ref=self.customer_ref,
            catalogue=self.catalogue,
            now=self.clock(),
            rng=self.rng,
        )
        return event

    def _target(self) -> PlacedOrder:
        if self.order is None:  # a follow-up with no order yet: place one first, quietly
            self.run("new_order")
        assert self.order is not None
        return self.order

    def build(self, scenario: str) -> tuple[bytes, str]:
        """The raw body and the secret to sign it with."""
        now = self.clock()
        if scenario == "replay_last":
            if self.last_raw is None:
                self.run("new_order")
            assert self.last_raw is not None
            return self.last_raw, self.endpoint.secret
        if scenario == "bad_signature":
            event, _ = build_new_order(
                source_key=self.endpoint.source_key,
                customer_ref=self.customer_ref,
                catalogue=self.catalogue,
                now=now,
                rng=self.rng,
            )
            return encode(event), "not-the-secret-" + self.endpoint.secret[::-1]
        if scenario == "new_order":
            return encode(self._new_order()), self.endpoint.secret
        target = self._target()
        if scenario == "late_delivery":
            event = build_delivered(target, late=True, rng=self.rng)
        elif scenario == "on_time_delivery":
            event = build_delivered(target, late=False, rng=self.rng)
        elif scenario == "cancel":
            event = build_cancelled(target, now=now, rng=self.rng)
        elif scenario == "complaint":
            event = build_complaint(target, now=now, rng=self.rng)
        else:
            raise ValueError(f"unknown scenario {scenario}")
        return encode(event), self.endpoint.secret

    def run(self, scenario: str) -> StepResult:
        raw, secret = self.build(scenario)
        res = self._post(raw, secret)
        try:
            body: Any = res.json()
        except ValueError:
            body = {}
        body = body if isinstance(body, dict) else {}
        sent = json.loads(raw)
        if scenario != "bad_signature":
            self.last_raw = raw  # a rejected body is never what a partner would retry
        step = StepResult(
            scenario=scenario,
            http_status=res.status_code,
            status=str(body.get("status", "error")),
            reason=body.get("reason"),
            event_id=sent.get("event_id"),
            order_ref=(sent.get("order") or {}).get("ref"),
        )
        self.history.append(step)
        return step


def describe(step: StepResult) -> str:
    """One clean line per step."""
    mark = "ok " if step.ok else "!! "
    if step.status == "rejected":
        what = f"rejected (HTTP {step.http_status}): signature check failed, nothing saved"
    elif step.status == "duplicate":
        what = "duplicate: already received, nothing changed"
    elif step.status == "applied":
        what = "applied: signature verified"
    elif step.status == "ignored":
        what = f"ignored: {(step.reason or 'no reason given').replace('_', ' ')}"
    else:
        what = f"unexpected answer (HTTP {step.http_status})"
    order = f"  order {step.order_ref}" if step.order_ref and step.status != "rejected" else ""
    tail = "" if step.ok else f"  (expected {step.expected})"
    return f"{mark}{LABELS[step.scenario]:<18} {what}{order}{tail}"


# --- API helpers -----------------------------------------------------------------------------


class SetupError(RuntimeError):
    """Something the demo needs is missing; the message says how to fix it."""


def login(client: httpx.Client, tenant: str | None, email: str | None, password: str | None) -> str:
    """A bearer token for the business's demo HQ user (or the given account)."""
    if not (email and password):
        res = client.get("/auth/demo-accounts")
        if res.status_code != 200:
            raise SetupError("Demo accounts are off on this server. Pass --email and --password.")
        hq = [
            a
            for a in res.json()
            if a["role"] == "hq_owner" and (tenant is None or a["tenant"] == tenant)
        ]
        if not hq:
            raise SetupError("No demo HQ user for that business. Check --tenant.")
        tenant, email, password = hq[0]["tenant"], hq[0]["email"], hq[0]["password"]
    if tenant is None:
        raise SetupError("Pass --tenant with --email and --password.")
    res = client.post("/auth/login", json={"tenant": tenant, "email": email, "password": password})
    if res.status_code != 200:
        raise SetupError(f"Login failed (HTTP {res.status_code}).")
    return res.json()["access_token"]


def read_endpoints(client: httpx.Client, token: str) -> list[Endpoint]:
    res = client.get("/admin/partner-endpoints", headers={"Authorization": f"Bearer {token}"})
    if res.status_code == 404:
        raise SetupError("No partner simulator here: run the API with APP_ENV=dev or test.")
    if res.status_code != 200:
        raise SetupError(f"Could not read the test endpoints (HTTP {res.status_code}).")
    out = []
    for e in res.json():
        if not e.get("secret"):
            raise SetupError("The server did not return a signing secret (dev/test only).")
        out.append(
            Endpoint(e["endpoint_id"], e["source_key"], e["label"], e["location_name"], e["secret"])
        )
    if not out:
        raise SetupError(
            "No test endpoints yet. Run: uv run python -m scripts.seed_partner_endpoints"
        )
    return out


def me_tenant(client: httpx.Client, token: str) -> str:
    res = client.get("/me", headers={"Authorization": f"Bearer {token}"})
    res.raise_for_status()
    return res.json()["tenant"]["slug"]


def catalogue_for(tenant_slug: str, location_name: str) -> list[CatalogueLine]:
    """Items of one brand the endpoint's location serves, from the tenant folder."""
    cfg = load_tenant(TENANTS_DIR / tenant_slug)
    loc = next((x for x in cfg.locations if x.name == location_name), None)
    brands = loc.brands if loc else [b.slug for b in cfg.brands]
    brand = brands[0] if brands else None
    return [CatalogueLine(i.sku, i.name, i.price_paise) for i in cfg.catalogue if i.brand == brand]


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Send simulated delivery-partner webhooks to a local API."
    )
    p.add_argument("--api", default=DEFAULT_API, help=f"API base URL (default {DEFAULT_API})")
    p.add_argument(
        "--tenant", help="business slug (default: the first business with a demo HQ user)"
    )
    p.add_argument("--email", help="HQ login email (default: the demo HQ user)")
    p.add_argument("--password", help="HQ login password (default: the demo password)")
    p.add_argument("--source", help="delivery app source key (default: the first test endpoint)")
    p.add_argument("--scenario", default="all", choices=("all", *SCENARIOS))
    p.add_argument(
        "--customer-ref", default=DEFAULT_CUSTOMER_REF, help="customer reference on new orders"
    )
    p.add_argument("--seed", type=int, default=None, help="random seed for event ids and items")
    args = p.parse_args(argv)

    with httpx.Client(base_url=args.api.rstrip("/"), timeout=15) as client:
        try:
            token = login(client, args.tenant, args.email, args.password)
            slug = me_tenant(client, token)
            endpoints = read_endpoints(client, token)
            ep = (
                next((e for e in endpoints if e.source_key == args.source), None)
                if args.source
                else endpoints[0]
            )
            if ep is None:
                have = ", ".join(e.source_key for e in endpoints)
                raise SetupError(f"No test endpoint for {args.source}. Have: {have}")
            catalogue = catalogue_for(slug, ep.location_name)
            if not catalogue:
                raise SetupError("No catalogue items for that location.")
        except (SetupError, httpx.HTTPError) as exc:
            print(f"Cannot start: {exc}", file=sys.stderr)
            return 2

        print(f"Simulated partner: {ep.label} -> {ep.location_name}")
        print("Test endpoint, not a live connection. No real partner is called.")
        sender = Sender(client, ep, args.customer_ref, catalogue, random.Random(args.seed))
        steps = STORY if args.scenario == "all" else (args.scenario,)
        try:
            for s in steps:
                shown = len(sender.history)
                sender.run(s)  # a follow-up with no order yet places one first; print both
                for step in sender.history[shown:]:
                    print(describe(step))
        except httpx.HTTPError as exc:
            print(f"Request failed: {exc.__class__.__name__}", file=sys.stderr)
            return 2

    bad = [s for s in sender.history if not s.ok]
    print(
        "All steps answered as expected."
        if not bad
        else f"{len(bad)} step(s) answered differently."
    )
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
