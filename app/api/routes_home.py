"""HQ home (S23.H1-H3): GET /home answers "what needs me today?" in four sections.

hq_owner sees the whole business, franchisee_owner only their own outlets (totals included);
any other role gets 403, the answer /insights gives (location managers keep the queue as their
landing page). Every query runs in the caller's RLS-scoped session; scope comes from the token
and the only client input, the channel filter, can only narrow it. Read-only: nothing here
writes, proposes or sends.

Attribution matches /insights: an order, case, refund or voucher belongs to the location and
brand of the order it is about. Days are calendar days in the tenant's business time zone.
"""

import re
import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import and_, select, text
from sqlalchemy.orm import Session

from app.api.deps import get_clock, tenant_db
from app.api.routes_insights import (
    DECISION_SLA_MINUTES,
    VOUCHER_ACTIONS,
    SampleMetric,
    require_insights,
)
from app.config import get_settings
from app.core import home as rules
from app.core.business_time import DEFAULT_TIMEZONE
from app.core.eval_results import MIN_SAMPLE, metric
from app.core.models import (
    ActionProposal,
    Approval,
    Brand,
    Campaign,
    CampaignApproval,
    Case,
    FeatureFlag,
    Location,
    Signal,
    Transaction,
)
from app.core.settings_resolver import effective_settings
from app.core.tenancy import TenantContext
from app.engine import approvals as engine_approvals
from app.engine import privacy_queue
from app.engine.offer_state import REASON_WAITING, queue_reasons
from app.modules.growth import campaigns as camp

router = APIRouter(tags=["home"])

NEEDS_LIMIT = 20  # items listed; `total` says how many there are in all
CHANNEL_PATTERN = r"^[a-z0-9_]{1,32}$"
NO_PAYOUT_DATA = "No payout data yet"
MONEY_DAYS = 7


# --- response models ---------------------------------------------------------------------


class NeedsItem(BaseModel):
    """One thing waiting for this person. `id` is the record the link opens: the proposal for
    `approval`, the campaign for `campaign_approval`, the signal, or the data request."""

    kind: Literal["approval", "campaign_approval", "signal", "privacy_request"]
    id: uuid.UUID
    case_id: uuid.UUID | None = None
    signal_id: uuid.UUID | None = None
    location_name: str | None = None
    since: datetime
    due_at: datetime | None = None  # the item's own deadline, when it has one
    overdue: bool = False
    action: str | None = None  # approval: the remedy proposed
    amount_paise: int | None = None
    order_ref: str | None = None
    budget_paise: int | None = None  # campaign approval
    metric: str | None = None  # signal
    drop_bp: int | None = None  # signal
    days_left: int | None = None  # privacy request, from the privacy queue
    customer_ref: str | None = None  # privacy request: masked reference only


class NeedsYou(BaseModel):
    items: list[NeedsItem]
    total: int
    truncated: bool


class Comparison(BaseModel):
    """Against the median of the same weekday over the previous four weeks. `low_sample` (too
    few orders on those days) hides the usual level and any percentage."""

    state: Literal["measured", "low_sample"]
    usual_tenths: int | None
    change_percent_tenths: int | None
    direction: Literal["up", "down", "same"] | None
    label: str


class DayCount(BaseModel):
    actual: int  # always shown, whatever the sample
    usual: Comparison


class YesterdayGroup(BaseModel):
    id: uuid.UUID | None
    name: str
    orders: DayCount
    late: DayCount
    complaints: DayCount
    refunds: DayCount
    late_share: SampleMetric  # late orders as a share of yesterday's orders
    baseline_orders: int  # orders on the four baseline days together


class Yesterday(BaseModel):
    date: date
    timezone: str
    group_by: Literal["brand", "location"]
    channel: str | None
    channels: list[str]  # order sources seen in scope, for the filter
    baseline_days: list[date]
    late_after_minutes: int
    min_sample: int
    groups: list[YesterdayGroup]
    total: YesterdayGroup


class Deductions(BaseModel):
    state: Literal["unknown"] = "unknown"
    paise: None = None
    label: str = NO_PAYOUT_DATA


class MoneyWindow(BaseModel):
    start: date
    end: date
    refunds_count: int
    refunds_paise: int
    vouchers_count: int
    vouchers_paise: int
    total_paise: int  # refunds + vouchers; deductions are unknown, so never added
    deductions: Deductions


class MoneyLost(BaseModel):
    channel: str | None
    yesterday: MoneyWindow
    last_7_days: MoneyWindow


class FixSignal(BaseModel):
    id: uuid.UUID
    location_id: uuid.UUID
    location_name: str | None
    metric: str
    baseline_bp: int
    recent_bp: int
    baseline_n: int
    recent_n: int
    drop_bp: int
    findings: list[str]
    hypotheses: list[str]
    diagnosis_source: str
    recent_end: datetime


class FixThisWeek(BaseModel):
    state: Literal["signal", "none", "module_off"]
    signal: FixSignal | None = None


class HomeResponse(BaseModel):
    as_of: datetime
    demo_data: bool
    growth_enabled: bool
    needs_you: NeedsYou
    yesterday: Yesterday
    money_lost: MoneyLost
    fix_this_week: FixThisWeek


# --- "Needs you now" ---------------------------------------------------------------------


def _approval_items(ctx: TenantContext, db: Session) -> list[NeedsItem]:
    """Undecided remedy proposals in scope, as "Cases to handle" lists them: the case awaits a
    decision, and a case whose customer is still being asked is left out (it is not in the
    queue yet either)."""
    query = (
        select(ActionProposal, Case.id, Transaction.external_ref, Location.name)
        .join(Case, Case.id == ActionProposal.case_id)
        .outerjoin(Transaction, Transaction.id == Case.transaction_id)
        .outerjoin(Location, Location.id == Transaction.location_id)
        .outerjoin(Approval, Approval.proposal_id == ActionProposal.id)
        .where(
            Approval.id.is_(None),
            engine_approvals.not_superseded(),
            # As "Cases to handle" lists them: the case itself is waiting for a decision.
            Case.status == "awaiting_approval",
        )
        .order_by(ActionProposal.created_at, ActionProposal.id)
    )
    if ctx.role != "hq_owner":
        query = query.where(and_(Transaction.id.is_not(None), ctx.visible_orders()))
    rows = db.execute(query).all()
    # Real time, as the queue uses: the dev clock must not reopen a question the gate closed.
    real_now = datetime.now(UTC)
    waiting = queue_reasons(db, [p.id for p, *_ in rows], real_now)
    sla = timedelta(minutes=DECISION_SLA_MINUTES)
    out = []
    for proposal, case_id, order_ref, location_name in rows:
        if waiting.get(proposal.id) == REASON_WAITING:
            continue
        due = proposal.created_at + sla
        out.append(
            NeedsItem(
                kind="approval",
                id=proposal.id,
                case_id=case_id,
                location_name=location_name,
                since=proposal.created_at,
                due_at=due,
                # Proposal times are real database times, so judge the deadline in real time.
                overdue=real_now > due,
                action=proposal.action,
                amount_paise=proposal.amount_paise,
                order_ref=order_ref,
            )
        )
    return out


def _campaign_items(
    ctx: TenantContext, db: Session, now: datetime, names: dict[uuid.UUID, str]
) -> list[NeedsItem]:
    """Campaigns waiting for approval that this person could approve: in scope, unexpired,
    not proposed by them (four eyes) and not already decided by them."""
    decided = select(CampaignApproval.campaign_id).where(CampaignApproval.decided_by == ctx.user_id)
    rows = db.scalars(
        select(Campaign).where(
            Campaign.status == "pending_approval",
            Campaign.expires_at > now,
            Campaign.id.not_in(decided),
        )
    )
    return [
        NeedsItem(
            kind="campaign_approval",
            id=c.id,
            signal_id=c.signal_id,
            location_name=names.get(c.location_id),
            since=c.created_at,
            due_at=c.expires_at,
            budget_paise=c.budget_paise,
        )
        for c in rows
        if camp.in_scope(ctx, c.location_id) and c.created_by != ctx.user_id
    ]


def _open_signals(ctx: TenantContext, db: Session) -> list[Signal]:
    """Signals nobody has picked up: still open and with no campaign, in scope, largest drop
    first."""
    has_campaign = select(Campaign.signal_id)
    rows = db.scalars(
        select(Signal)
        .where(Signal.status == "open", Signal.id.not_in(has_campaign))
        .order_by(Signal.drop_bp.desc(), Signal.recent_end.desc(), Signal.id)
    )
    return [s for s in rows if camp.in_scope(ctx, s.location_id)]


def _privacy_items(db: Session, now: datetime, settings: dict) -> list[NeedsItem]:
    """Open privacy requests within the due-soon days of their target date, or past it, from
    the privacy queue itself (same target, same days left). `settings` are the effective
    settings this request already loaded, so the queue does not load them again."""
    within_days = rules.due_soon_days(settings)
    out = []
    for item in privacy_queue.queue(db, now, settings)["items"]:
        if item["days_left"] > within_days and not item["overdue"]:
            continue
        out.append(
            NeedsItem(
                kind="privacy_request",
                id=uuid.UUID(item["id"]),
                since=item["received_at"],
                due_at=item["target_at"],
                overdue=item["overdue"],
                days_left=item["days_left"],
                customer_ref=item["customer_ref"],
            )
        )
    return out


def _opened_within_week(signal: Signal, now: datetime | None = None) -> bool:
    """A signal opened in the last FIX_WINDOW_DAYS. created_at is stored in real time, so the
    window is judged in real time too (as approval deadlines are): moving the dev clock must not
    hide a signal opened today. `now` is for tests only."""
    now = now or datetime.now(UTC)
    return signal.created_at >= now - timedelta(days=rules.FIX_WINDOW_DAYS)


def _rank_key(item: NeedsItem) -> rules.NeedsKey:
    return rules.NeedsKey(
        kind=item.kind,
        id=str(item.id),
        since=item.since,
        due_at=item.due_at,
        weight=item.drop_bp or 0,
    )


# --- "Yesterday" and "Money lost" ----------------------------------------------------------

_SCOPE = "t.tenant_id = :tid AND t.location_id = ANY(CAST(:locs AS uuid[])){brand}{channel}"
_LOCAL_DAY = "({col} AT TIME ZONE :tz)::date"

_Y_ORDERS = (
    "SELECT {g} AS grp, d.day AS day, count(*) AS orders, "
    "count(*) FILTER (WHERE f.completed_at IS NOT NULL "
    "AND f.completed_at - f.promised_at >= make_interval(mins => d.late_min) "
    "AND NOT (COALESCE(f.attributes->>'delay_cause', '') = ANY(CAST(:excluded AS text[])))) "
    "AS late FROM transactions t "
    "JOIN unnest(CAST(:days AS date[]), CAST(:late_mins AS int[])) AS d(day, late_min) "
    "ON d.day = " + _LOCAL_DAY.format(col="t.placed_at") + " "
    "LEFT JOIN fulfilments f ON f.tenant_id = t.tenant_id AND f.transaction_id = t.id "
    "WHERE " + _SCOPE + " AND t.status <> 'cancelled' "
    "AND t.placed_at >= :lo AND t.placed_at < :hi GROUP BY 1, 2"
)
_Y_CASES = (
    "SELECT {g} AS grp, " + _LOCAL_DAY.format(col="c.opened_at") + " AS day, count(*) AS n "
    "FROM cases c JOIN transactions t ON t.tenant_id = c.tenant_id AND t.id = c.transaction_id "
    "WHERE " + _SCOPE + " AND COALESCE(c.category, '') <> ALL(CAST(:not_complaints AS text[])) "
    "AND c.opened_at >= :lo AND c.opened_at < :hi GROUP BY 1, 2"
)
# The first local day each group (and channel) has any order: baseline weeks before it are
# unknown, not zero.
_FIRST_DAY = (
    "SELECT {g} AS grp, min(" + _LOCAL_DAY.format(col="t.placed_at") + ") AS first "
    "FROM transactions t WHERE " + _SCOPE + " AND t.status <> 'cancelled' "
    "AND t.placed_at < :hi GROUP BY 1"
)
# Same approximation as /insights: a confirmed refund or voucher is dated by updated_at.
_REFUNDS = (
    "SELECT {g} AS grp, " + _LOCAL_DAY.format(col="r.updated_at") + " AS day, count(*) AS n, "
    "COALESCE(sum(r.amount_paise), 0) AS paise FROM refund_operations r "
    "JOIN transactions t ON t.tenant_id = r.tenant_id AND t.id = r.transaction_id "
    "WHERE " + _SCOPE + " AND r.status = 'succeeded' "
    "AND r.updated_at >= :lo AND r.updated_at < :hi GROUP BY 1, 2"
)
_VOUCHERS = (
    "SELECT {g} AS grp, " + _LOCAL_DAY.format(col="e.updated_at") + " AS day, count(*) AS n, "
    "COALESCE(sum(p.amount_paise), 0) AS paise FROM executions e "
    "JOIN action_proposals p ON p.tenant_id = e.tenant_id AND p.id = e.proposal_id "
    "JOIN cases c ON c.tenant_id = p.tenant_id AND c.id = p.case_id "
    "JOIN transactions t ON t.tenant_id = c.tenant_id AND t.id = c.transaction_id "
    "WHERE " + _SCOPE + " AND e.status = 'succeeded' AND p.action = ANY(:actions) "
    "AND e.updated_at >= :lo AND e.updated_at < :hi GROUP BY 1, 2"
)
_CHANNELS = (
    "SELECT DISTINCT t.source FROM transactions t WHERE "
    + _SCOPE
    + " AND t.placed_at >= :lo AND t.placed_at < :hi"
)


class _Scope:
    """The caller's visible locations and brands, and the SQL that keeps every query in them."""

    def __init__(self, ctx: TenantContext, db: Session, channel: str | None, group_by: str):
        self.locations = [
            loc
            for loc in db.scalars(select(Location).order_by(Location.slug))
            if ctx.can_see_location(loc.id)
        ]
        self.brands = [
            b
            for b in db.scalars(select(Brand).order_by(Brand.slug))
            if not ctx.brand_ids or b.id in ctx.brand_ids
        ]
        self.params: dict = {"tid": ctx.tenant_id, "locs": [str(x.id) for x in self.locations]}
        self.brand_sql = ""
        if ctx.brand_ids:
            self.params["brands"] = [str(b.id) for b in self.brands]
            self.brand_sql = " AND t.brand_id = ANY(CAST(:brands AS uuid[]))"
        self.channel_sql = ""
        if channel is not None:
            self.params["channel"] = channel
            self.channel_sql = " AND t.source = :channel"
        self.group_by = group_by
        self.gexpr = "t.brand_id" if group_by == "brand" else "t.location_id"
        rows = self.brands if group_by == "brand" else self.locations
        self.groups = [(r.id, r.name) for r in rows]

    def render(self, sql: str, *, channel: bool = True) -> str:
        sql = sql.replace("{g}", self.gexpr).replace("{brand}", self.brand_sql)
        return sql.replace("{channel}", self.channel_sql if channel else "")


# Each figure query becomes one arm of a single UNION ALL, so the page costs one database round
# trip for all its counts instead of seven (each round trip to the hosted database is ~60 ms).
# Every arm has the same columns: kind, group, local day, two numbers and an order source.
# (kind, query, select list, lower bound param, channel filter applies)
_ARMS = (
    ("orders", _Y_ORDERS, "grp, day, orders, late, NULL", "lo_y", True),
    ("complaints", _Y_CASES, "grp, day, n, 0, NULL", "lo_y", True),
    # One refunds arm serves both sections: the yesterday window (baseline weeks) starts before
    # the money window, and each section keeps only its own days.
    ("refunds", _REFUNDS, "grp, day, n, paise, NULL", "lo_y", True),
    ("vouchers", _VOUCHERS, "grp, day, n, paise, NULL", "lo_m", True),
    ("first", _FIRST_DAY, "grp, first, 0, 0, NULL", None, True),
    ("channel", _CHANNELS, "NULL, NULL, 0, 0, source", "lo_y", False),
)
_LO = re.compile(r":lo\b")


class _Figures:
    """Rows of the single figures query, by kind."""

    def __init__(self, rows):
        self.by_kind: dict[str, list] = {}
        for r in rows:
            self.by_kind.setdefault(r.kind, []).append(r)

    def __call__(self, kind: str) -> list:
        return self.by_kind.get(kind, [])


def _figures(
    db: Session, scope: _Scope, settings: dict, tz_name: str, day: date, base: list[date]
) -> _Figures:
    tz = ZoneInfo(tz_name)
    days = [day, *base]
    lo_y, hi = _bounds(tz, min(days), day)
    lo_m, _ = _bounds(tz, day - timedelta(days=MONEY_DAYS - 1), day)
    tiers = settings.get("late_delivery_tiers") or []
    arms = []
    for kind, sql, cols, lo, channel in _ARMS:
        body = scope.render(sql, channel=channel)
        if lo:
            body = _LO.sub(f":{lo}", body)
        a, b, c, d, e = (x.strip() for x in cols.split(","))
        arms.append(
            f"SELECT '{kind}'::text AS kind, CAST({a} AS uuid) AS grp, CAST({b} AS date) AS day, "
            f"CAST({c} AS bigint) AS a, CAST({d} AS bigint) AS b, CAST({e} AS text) AS src "
            f"FROM ({body}) AS {kind}_q"
        )
    params = {
        **scope.params,
        "lo_y": lo_y,
        "lo_m": lo_m,
        "hi": hi,
        "tz": tz_name,
        "days": days,
        "late_mins": [rules.late_threshold_minutes(tiers, d) for d in days],
        "excluded": [str(c) for c in settings.get("late_delivery_excluded_causes") or []],
        "not_complaints": list(rules.NOT_COMPLAINTS),
        "actions": list(VOUCHER_ACTIONS),
    }
    return _Figures(db.execute(text(" UNION ALL ".join(arms)), params))


def _bounds(tz: ZoneInfo, first: date, last: date) -> tuple[datetime, datetime]:
    """UTC-comparable bounds of local days first..last inclusive."""
    return (
        datetime.combine(first, time.min, tzinfo=tz),
        datetime.combine(last + timedelta(days=1), time.min, tzinfo=tz),
    )


def _group(
    gid: uuid.UUID | None,
    name: str,
    per_day: dict[date, dict[str, int]],
    day: date,
    base: list[date],
    first_day: date | None = None,
) -> YesterdayGroup:
    today = per_day.get(day, {})
    baseline_orders = sum(per_day.get(d, {}).get("orders", 0) for d in base)
    complete = rules.history_complete(base, first_day)

    def count(key: str) -> DayCount:
        values = [per_day.get(d, {}).get(key, 0) for d in base]
        actual = today.get(key, 0)
        return DayCount(
            actual=actual,
            usual=Comparison(**rules.compare(actual, values, baseline_orders, complete)),
        )

    orders = today.get("orders", 0)
    return YesterdayGroup(
        id=gid,
        name=name,
        orders=count("orders"),
        late=count("late"),
        complaints=count("complaints"),
        refunds=count("refunds"),
        late_share=SampleMetric(**metric(min(today.get("late", 0), orders), orders, True)),
        baseline_orders=baseline_orders,
    )


def _yesterday(
    scope: _Scope,
    figures: _Figures,
    settings: dict,
    tz_name: str,
    day: date,
    base: list[date],
    channel: str | None,
) -> Yesterday:
    days = [day, *base]
    tiers = settings.get("late_delivery_tiers") or []
    wanted = set(days)
    acc: dict[uuid.UUID, dict[date, dict[str, int]]] = {gid: {} for gid, _ in scope.groups}

    def add(grp, d, key, n):
        if grp in acc and d in wanted:
            acc[grp].setdefault(d, {})[key] = int(n)

    for r in figures("orders"):
        add(r.grp, r.day, "orders", r.a)
        add(r.grp, r.day, "late", r.b)
    for r in figures("complaints"):
        add(r.grp, r.day, "complaints", r.a)
    for r in figures("refunds"):
        add(r.grp, r.day, "refunds", r.a)

    total: dict[date, dict[str, int]] = {}
    for per_day in acc.values():
        for d, counts in per_day.items():
            for k, v in counts.items():
                total.setdefault(d, {})[k] = total.get(d, {}).get(k, 0) + v

    first = {r.grp: r.day for r in figures("first")}
    # The total's history starts with its earliest group: a newer outlet's earlier weeks were
    # real zero days for the business as a whole.
    known = [d for d in first.values() if d is not None]
    total_first = min(known) if known else None

    channels = sorted(r.src for r in figures("channel") if r.src is not None)
    return Yesterday(
        date=day,
        timezone=tz_name,
        group_by=scope.group_by,  # type: ignore[arg-type]
        channel=channel,
        channels=channels,
        baseline_days=base,
        late_after_minutes=rules.late_threshold_minutes(tiers, day),
        min_sample=MIN_SAMPLE,
        groups=[
            _group(gid, name, acc[gid], day, base, first.get(gid)) for gid, name in scope.groups
        ],
        total=_group(None, "Total", total, day, base, total_first),
    )


def _money(figures: _Figures, day: date, channel: str | None) -> MoneyLost:
    first = day - timedelta(days=MONEY_DAYS - 1)
    by_day: dict[date, list[int]] = {}  # day -> [refund n, refund paise, voucher n, paise]
    for r in figures("refunds"):
        slot = by_day.setdefault(r.day, [0, 0, 0, 0])
        slot[0] += int(r.a)
        slot[1] += int(r.b)
    for r in figures("vouchers"):
        slot = by_day.setdefault(r.day, [0, 0, 0, 0])
        slot[2] += int(r.a)
        slot[3] += int(r.b)

    def window(start: date) -> MoneyWindow:
        rn = rp = vn = vp = 0
        for d, (a, b, c, e) in by_day.items():
            if start <= d <= day:
                rn, rp, vn, vp = rn + a, rp + b, vn + c, vp + e
        return MoneyWindow(
            start=start,
            end=day,
            refunds_count=rn,
            refunds_paise=rp,
            vouchers_count=vn,
            vouchers_paise=vp,
            total_paise=rp + vp,
            deductions=Deductions(),
        )

    return MoneyLost(channel=channel, yesterday=window(day), last_7_days=window(first))


# --- the route ---------------------------------------------------------------------------


@router.get("/home")
def home(
    channel: str | None = Query(None, pattern=CHANNEL_PATTERN),
    ctx: TenantContext = Depends(require_insights),
    db: Session = Depends(tenant_db),
    now: datetime = Depends(get_clock),
) -> HomeResponse:
    settings = effective_settings(db)
    tz_name = settings.get("business_timezone") or DEFAULT_TIMEZONE
    day = now.astimezone(ZoneInfo(tz_name)).date() - timedelta(days=1)
    growth = bool(db.scalar(select(FeatureFlag.enabled).where(FeatureFlag.key == "growth")))
    scope = _Scope(ctx, db, channel, rules.group_by_setting(settings))
    names = {loc.id: loc.name for loc in scope.locations}

    items = _approval_items(ctx, db)
    signals: list[Signal] = []
    if growth:  # a switched-off module drops its items
        items += _campaign_items(ctx, db, now, names)
        signals = _open_signals(ctx, db)
        items += [
            NeedsItem(
                kind="signal",
                id=s.id,
                location_name=names.get(s.location_id),
                since=s.recent_end,
                metric=s.metric,
                drop_bp=s.drop_bp,
            )
            for s in signals
        ]
    if ctx.role == "hq_owner":  # the privacy queue is HQ-only
        items += _privacy_items(db, now, settings)
    ranked = rules.rank_needs(items, _rank_key)
    base = rules.baseline_days(day)
    figures = _figures(db, scope, settings, tz_name, day, base)

    if not growth:
        fix = FixThisWeek(state="module_off")
    elif not (recent := [s for s in signals if _opened_within_week(s)]):
        fix = FixThisWeek(state="none")
    else:
        top = recent[0]
        fix = FixThisWeek(
            state="signal",
            signal=FixSignal(
                id=top.id,
                location_id=top.location_id,
                location_name=names.get(top.location_id),
                metric=top.metric,
                baseline_bp=top.baseline_bp,
                recent_bp=top.recent_bp,
                baseline_n=top.baseline_n,
                recent_n=top.recent_n,
                drop_bp=top.drop_bp,
                findings=[str(x) for x in top.diagnosis.get("findings") or []],
                hypotheses=[str(x) for x in top.diagnosis.get("hypotheses") or []],
                diagnosis_source=top.diagnosis_source,
                recent_end=top.recent_end,
            ),
        )

    return HomeResponse(
        as_of=now,
        demo_data=get_settings().app_env != "prod",
        growth_enabled=growth,
        needs_you=NeedsYou(
            items=ranked[:NEEDS_LIMIT], total=len(ranked), truncated=len(ranked) > NEEDS_LIMIT
        ),
        yesterday=_yesterday(scope, figures, settings, tz_name, day, base, channel),
        money_lost=_money(figures, day, channel),
        fix_this_week=fix,
    )
