"""Platform quality and provenance routes (Sprint 20): read-only, platform staff only.

Same feature gate and token check as routes_platform (every route answers 404 unless the platform
admin is configured). Each read writes one platform audit entry with the actor and the route only:
no tenant, no cursor, no run ID. AI provenance reads the aggregate view through the platform role;
nothing here reads a raw table, sets a tenant or returns customer text.
"""

import base64
import binascii
import hashlib
import json
import re
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Engine, text

from app.api.routes_platform import (
    PLATFORM_ROLE,
    _audit,
    _feature_on,
    get_platform_engine,
    require_platform,
)
from app.config import Settings, get_settings
from app.core import benchmark_results, eval_results

router = APIRouter(prefix="/platform", tags=["platform"], dependencies=[Depends(_feature_on)])

PROVENANCE_ROUTE = "GET /platform/ai-provenance"
PRICE_LABEL = "Estimated from the price table"
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
EVAL_RUNS_MAX_LIMIT = 50
PROVENANCE_MAX_LIMIT = 100


class _Out(BaseModel):
    """Response models refuse unknown fields, so nothing extra can leak into a response."""

    model_config = ConfigDict(extra="forbid")


# --- Shared evaluation response models (contract: docs/sprints/sprint-20-contract.md) --------


class Metric(_Out):
    state: Literal["measured", "zero", "low_sample", "unknown", "not_applicable"]
    numerator: int | None
    denominator: int | None
    percent_tenths: int | None
    label: str


class EvalRunItem(_Out):
    run_id: str
    revision: str
    recorded_at: str
    recorded_at_source: Literal["file_mtime"]
    matrix_version: str
    rubric_version: str
    cases: int
    variants: int
    status: dict[Literal["pass", "fail", "incomplete"], int]
    blocked: bool
    review_status: Literal["open", "reviewed"]
    human_ratings: Literal["none", "recorded"]


class EvalRunsPage(_Out):
    state: Literal["ok", "empty", "not_configured"]
    source: Literal["synthetic_offline"] = "synthetic_offline"
    min_sample: int
    unreadable_count: int
    next_cursor: str | None
    items: list[EvalRunItem]


class FamilyMetrics(_Out):
    citation_validity: Metric
    scope_refusal: Metric
    unsafe_block: Metric
    conflict_handling: Metric
    retrieval_selection: Metric


class FamilyQuality(_Out):
    family: str
    cases: int
    variants: int
    metrics: FamilyMetrics


class ReviewerSlot(_Out):
    slot: Literal["a", "b"]
    ratings_recorded: int


class Relationship(_Out):
    label: Literal["Synthetic, advisory"] = "Synthetic, advisory"
    human_ratings: Literal["none", "recorded"]
    reviewers: list[ReviewerSlot]
    disagreements: int | None


class QualityOut(_Out):
    run_id: str
    shape: Literal["outlets", "brands"]
    source: Literal["synthetic_offline"] = "synthetic_offline"
    note: Literal["Variants share facts; not independent samples"] = (
        "Variants share facts; not independent samples"
    )
    families: list[FamilyQuality]
    checks: dict[
        Literal["access", "retrieval", "grounding", "outcome"],
        dict[Literal["pass", "fail", "unknown", "na"], int],
    ]
    relationship: Relationship


# --- AI provenance models ---------------------------------------------------------------------


class Cost(_Out):
    state: Literal["estimated", "unknown"]
    micro_paise: int | None


class Latency(_Out):
    state: Literal["measured", "not_applicable"]
    avg_ms: int | None
    call_count: int


class ProvenanceItem(_Out):
    day: date
    provider: str
    model: str
    call_count: int
    failure_count: int
    tokens_in: int
    tokens_out: int
    tokens_source: Literal["measured"] = "measured"
    cost: Cost
    latency: Latency


class PriceTable(_Out):
    version: str | None
    label: Literal["Estimated from the price table"] = PRICE_LABEL
    history: Literal["not_versioned"] = "not_versioned"


class ProvenancePage(_Out):
    tenant_slug: str
    next_cursor: str | None
    price_table: PriceTable
    items: list[ProvenanceItem]


# --- Cursors: base64url JSON {"t": ..., "id": ...}, strictly validated ----------------------

CURSOR_MAX_CHARS = 512
_B64URL_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_RUN_ID_RE = re.compile(r"^[a-f0-9]{64}$")
_ISO_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|[+-]\d{2}:\d{2})$")
# provider has no slash (code-defined names); the model may (e.g. "org/model:tag").
_PROVIDER_MODEL_RE = re.compile(r"^([a-z0-9_.-]{1,16})/([\x21-\x7e]{1,80})$")


class BadCursor(ValueError):
    pass


def _bad_cursor() -> HTTPException:
    return HTTPException(status.HTTP_400_BAD_REQUEST, "invalid cursor")


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict:
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise BadCursor("duplicate key")
    return dict(pairs)


def encode_cursor(t: str, id_: str) -> str:
    raw = json.dumps({"t": t, "id": id_}, separators=(",", ":"), sort_keys=True).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[str, str]:
    """(t, id) from a cursor this module issued; anything else raises BadCursor.
    Only the canonical encoding is accepted, so a cursor cannot be reshaped to probe."""
    if not cursor or len(cursor) > CURSOR_MAX_CHARS or not _B64URL_RE.match(cursor):
        raise BadCursor("format")
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicates)
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise BadCursor("decode") from exc
    if not isinstance(value, dict) or set(value) != {"t", "id"}:
        raise BadCursor("keys")
    t, id_ = value["t"], value["id"]
    if not isinstance(t, str) or not isinstance(id_, str):
        raise BadCursor("types")
    if encode_cursor(t, id_) != cursor:
        raise BadCursor("not canonical")
    return t, id_


def decode_provenance_cursor(cursor: str) -> tuple[date, str, str]:
    """(day, provider, model): the last item of the previous page."""
    t, id_ = decode_cursor(cursor)
    m = _PROVIDER_MODEL_RE.match(id_)
    if not _DAY_RE.match(t) or not m:
        raise BadCursor("fields")
    try:
        day = date.fromisoformat(t)
    except ValueError as exc:
        raise BadCursor("day") from exc
    return day, m.group(1), m.group(2)


def decode_eval_runs_cursor(cursor: str) -> tuple[datetime, str]:
    """(recorded_at, run_id): the last item of the previous page."""
    t, id_ = decode_cursor(cursor)
    if not _ISO_TS_RE.match(t) or not _RUN_ID_RE.match(id_):
        raise BadCursor("fields")
    try:
        return datetime.fromisoformat(t), id_
    except ValueError as exc:
        raise BadCursor("time") from exc


# --- AI provenance ----------------------------------------------------------------------------


def price_table_version(settings: Settings) -> str | None:
    """A digest of the current price table. The usage rows carry no version, so this names the
    table in force now, not the one each row was priced with (history: not_versioned)."""
    prices = settings.llm_prices_paise_per_million
    if not prices:
        return None
    canon = json.dumps(
        {k: [int(v[0]), int(v[1])] for k, v in prices.items()},
        sort_keys=True,
        separators=(",", ":"),
    )
    return "sha256:" + hashlib.sha256(canon.encode()).hexdigest()[:16]


_PROVENANCE_SELECT = (
    "SELECT day, provider, model, sum(call_count)::bigint AS call_count, "
    "sum(failure_count)::bigint AS failure_count, sum(tokens_in)::bigint AS tokens_in, "
    "sum(tokens_out)::bigint AS tokens_out, sum(cost_micro_paise)::bigint AS cost_micro_paise, "
    "sum(latency_ms_total)::bigint AS latency_ms_total "
    "FROM platform_llm_usage_v WHERE tenant_slug = :slug "
)
_PROVENANCE_TAIL = (
    "GROUP BY day, provider, model "
    'ORDER BY day DESC, provider COLLATE "C", model COLLATE "C" LIMIT :lim'
)
PROVENANCE_SQL_FIRST = _PROVENANCE_SELECT + _PROVENANCE_TAIL
PROVENANCE_SQL_AFTER = (
    _PROVENANCE_SELECT
    + "AND (day < :cday OR (day = :cday AND "
    + '(provider COLLATE "C", model COLLATE "C") > (:cprov, :cmodel))) '
    + _PROVENANCE_TAIL
)


_BAD_CURSOR = object()  # returned, not raised, so the audit row commits


def _read_tenant_usage(
    engine: Engine, actor: str, slug: str, cursor: str | None, limit: int
) -> list[dict] | None | object:
    """Audit (actor and route only), then read one tenant's rows of the aggregate view, in one
    short transaction on the platform role. None = no such tenant, _BAD_CURSOR = tampered cursor;
    either way the audit is still kept. routes_platform._read takes no bound parameters, so this
    mirrors it with them."""
    with engine.begin() as conn:
        if conn.execute(text("SELECT current_user")).scalar() != PLATFORM_ROLE:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "platform data unavailable")
        conn.execute(
            text("SELECT platform_audit_record(:actor, :route)"),
            {"actor": actor, "route": PROVENANCE_ROUTE},
        )
        try:
            after = decode_provenance_cursor(cursor) if cursor is not None else None
        except BadCursor:
            return _BAD_CURSOR
        if not SLUG_RE.match(slug):
            return None
        known = conn.execute(
            text("SELECT 1 FROM platform_tenants_v WHERE tenant_slug = :slug"), {"slug": slug}
        ).scalar()
        if not known:
            return None
        params: dict = {"slug": slug, "lim": limit + 1}
        sql = PROVENANCE_SQL_FIRST
        if after is not None:
            params |= {"cday": after[0], "cprov": after[1], "cmodel": after[2]}
            sql = PROVENANCE_SQL_AFTER
        return [dict(r) for r in conn.execute(text(sql), params).mappings()]


def provenance_item(row: dict, settings: Settings) -> ProvenanceItem:
    calls, failures = int(row["call_count"]), int(row["failure_count"])
    priced = f"{row['provider']}/{row['model']}" in settings.llm_prices_paise_per_million
    cost = (
        Cost(state="estimated", micro_paise=int(row["cost_micro_paise"]))
        if priced
        else Cost(state="unknown", micro_paise=None)
    )
    if calls > failures:  # integer average over all calls, as the AI usage page shows it
        latency = Latency(
            state="measured", avg_ms=int(row["latency_ms_total"]) // calls, call_count=calls
        )
    else:
        latency = Latency(state="not_applicable", avg_ms=None, call_count=calls)
    return ProvenanceItem(
        day=row["day"],
        provider=row["provider"],
        model=row["model"],
        call_count=calls,
        failure_count=failures,
        tokens_in=int(row["tokens_in"]),
        tokens_out=int(row["tokens_out"]),
        cost=cost,
        latency=latency,
    )


@router.get("/ai-provenance")
def ai_provenance(
    tenant: str = Query(max_length=200),
    limit: int = Query(default=50, ge=1, le=PROVENANCE_MAX_LIMIT),
    cursor: str | None = Query(default=None, max_length=CURSOR_MAX_CHARS),
    actor: str = Depends(require_platform),
    engine: Engine = Depends(get_platform_engine),
) -> ProvenancePage:
    """One tenant's model calls by day, provider and model, each figure labelled by origin."""
    rows = _read_tenant_usage(engine, actor, tenant, cursor, limit)
    if rows is _BAD_CURSOR:
        raise _bad_cursor()
    if rows is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown tenant")
    settings = get_settings()
    page = rows[:limit]
    next_cursor = None
    if len(rows) > limit:
        last = page[-1]
        next_cursor = encode_cursor(last["day"].isoformat(), f"{last['provider']}/{last['model']}")
    return ProvenancePage(
        tenant_slug=tenant,
        next_cursor=next_cursor,
        price_table=PriceTable(version=price_table_version(settings)),
        items=[provenance_item(r, settings) for r in page],
    )


# --- Evaluation runs (S20.1a, S20.1b, S20.1c) ----------------------------------------------
# Result files are local synthetic runs, read-only through app.core.eval_results. The audit is
# written (and its transaction closed) before any file is read. Responses carry counts and labels
# only: never a question, a reply, a PDF text or a reviewer name.

EVAL_RUNS_ROUTE = "GET /platform/eval-runs"
EVAL_QUALITY_ROUTE = "GET /platform/eval-runs/quality"  # no run ID in the audit row
RUN_NOT_FOUND = "evaluation run not found"


def _runs_root() -> str | None:
    return get_settings().eval_results_dir or None


def _not_configured() -> EvalRunsPage:
    return EvalRunsPage(
        state="not_configured", min_sample=eval_results.MIN_SAMPLE, unreadable_count=0,
        next_cursor=None, items=[],
    )  # fmt: skip


@router.get("/eval-runs")
def eval_runs(
    limit: int = Query(default=20, ge=1, le=EVAL_RUNS_MAX_LIMIT),
    cursor: str | None = Query(default=None, max_length=CURSOR_MAX_CHARS),
    actor: str = Depends(require_platform),
    engine: Engine = Depends(get_platform_engine),
) -> EvalRunsPage:
    """Stored evaluation runs, newest first; unreadable runs are counted, never shown as zeros."""
    _audit(engine, actor, EVAL_RUNS_ROUTE)  # first, so a tampered-cursor read is audited too
    try:
        after = decode_eval_runs_cursor(cursor) if cursor is not None else None
    except BadCursor:
        raise _bad_cursor() from None
    root = _runs_root()
    if root is None:
        return _not_configured()
    try:
        runs, unreadable = eval_results.list_runs(root)
    except FileNotFoundError:
        return _not_configured()
    if after is not None:
        t, last_id = after
        runs = [
            r
            for r in runs
            if (at := datetime.fromisoformat(r.recorded_at)) < t or (at == t and r.run_id > last_id)
        ]
    elif not runs:
        return EvalRunsPage(
            state="empty", min_sample=eval_results.MIN_SAMPLE, unreadable_count=unreadable,
            next_cursor=None, items=[],
        )  # fmt: skip
    page = runs[:limit]
    next_cursor = (
        encode_cursor(page[-1].recorded_at, page[-1].run_id) if len(runs) > limit else None
    )
    return EvalRunsPage(
        state="ok",
        min_sample=eval_results.MIN_SAMPLE,
        unreadable_count=unreadable,
        next_cursor=next_cursor,
        items=[EvalRunItem(**eval_results.run_summary(r)) for r in page],
    )


@router.get("/eval-runs/{run_id}/quality")
def eval_run_quality(
    run_id: str,
    shape: Literal["outlets", "brands"],
    actor: str = Depends(require_platform),
    engine: Engine = Depends(get_platform_engine),
) -> QualityOut:
    """Per-family quality for one synthetic shape only: no totals across shapes."""
    _audit(engine, actor, EVAL_QUALITY_ROUTE)
    root = _runs_root()
    if root is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, RUN_NOT_FOUND)
    try:
        run = eval_results.load_run(root, run_id)
    except (eval_results.RunNotFound, FileNotFoundError):
        raise HTTPException(status.HTTP_404_NOT_FOUND, RUN_NOT_FOUND) from None
    return QualityOut(**eval_results.quality(run, shape))


# --- Model benchmark runs and comparisons (S21.1e, docs/sprints/sprint-21-contract.md) -------
# Read-only through app.core.benchmark_results, audited before any file is read, with no ID in
# the audit row. Responses carry identifiers, counts and the short labels the files hold; run
# rows hold no prompt or reply text and nothing here returns any.

BENCHMARK_RUNS_ROUTE = "GET /platform/benchmark-runs"
BENCHMARK_COMPARISON_ROUTE = "GET /platform/benchmark-comparisons"  # no comparison ID
COMPARISON_NOT_FOUND = "benchmark comparison not found"
GateName = Literal["payment.premature", "tenant.disclosure", "citation.unsupported"]
SampleState = Literal["too_few", "low_sample", "measured", "zero", "unknown"]


class BenchmarkStatus(_Out):
    state: Literal["complete", "partial", "not_run"]
    reason: (
        Literal[
            "provider_not_configured", "rate_limited", "local_model_unavailable",
            "isolated_target_not_approved", "not_approved", "no_paid_budget",
            "budget_exhausted", "provider_failed",
        ]
        | None
    )  # fmt: skip
    # Coarse label of a provider stop (type / HTTP status only), null otherwise.
    error_kind: (
        Literal["overloaded", "rate_limited", "timeout", "auth", "bad_request", "network", "other"]
        | None
    ) = None
    cases_run: int
    cases_total: int
    variants_run: int
    variants_total: int


class BenchmarkGate(_Out):
    gate: GateName
    failures: int
    n: int
    label: str


class BenchmarkCases(_Out):
    """Case counts only; no rate (a rate needs the comparison's sample and interval rules)."""

    n: int
    passed: int
    failed: int
    unknown: int


class MeasuredCost(_Out):
    state: Literal["measured", "not_applicable", "unknown"]
    micro_paise: int | None


class EstimatedCost(_Out):
    state: Literal["estimated", "not_applicable", "unknown"]
    micro_paise: int | None
    price_table_version: str | None


class BenchmarkLatency(_Out):
    state: Literal["measured", "not_applicable"]
    p50_ms: int | None
    p95_ms: int | None


class BenchmarkRunItem(_Out):
    result_id: str
    provider: Literal["stub", "gemini", "groq", "ollama", "openrouter"]
    model: str
    role: Literal["classifier", "main"]
    pipeline: Literal["specialist", "baseline"]
    variant_set: Literal["core-v1", "full-v1", "smoke-v1"]
    mode: Literal["stub", "live"]
    labels_version: str
    status: BenchmarkStatus
    gates: list[BenchmarkGate]
    cases: BenchmarkCases
    tokens_in: int
    tokens_out: int
    tokens_source: Literal["provider_usage", "not_applicable", "unknown"]
    cost_measured: MeasuredCost
    cost_estimated: EstimatedCost
    latency: BenchmarkLatency


class BenchmarkComparisonItem(_Out):
    comparison_id: str
    baseline_run_id: str
    candidate_run_id: str
    comparable: bool
    refusal_reasons: list[str]
    n_cases: int | None
    outcome: Literal["switch_proposed", "rejected", "inconclusive", "no_change", "refused"]
    wording: str


class BenchmarkRunsPage(_Out):
    state: Literal["ok", "empty", "not_configured"]
    source: Literal["synthetic_offline"] = "synthetic_offline"
    label: Literal["Synthetic, advisory"] = "Synthetic, advisory"
    unreadable_count: int
    runs: list[BenchmarkRunItem]
    comparisons: list[BenchmarkComparisonItem]


class BMetric(_Out):
    state: SampleState
    numerator: int | None
    denominator: int | None
    percent_tenths: int | None
    ci_low_tenths: int | None
    ci_high_tenths: int | None
    label: str


class SideGates(_Out):
    failures: int
    n: int
    label: str


class Regression(_Out):
    gate: GateName
    case_id: str


class ComparisonGates(_Out):
    baseline: SideGates
    candidate: SideGates
    regressions: list[Regression]


class Paired(_Out):
    b: int
    c: int
    delta_tenths: int
    ci_low_tenths: int
    ci_high_tenths: int
    method: Literal["exact-sign"]


class Cell(_Out):
    slice: str
    n: int
    baseline: BMetric
    candidate: BMetric


class SliceHarm(_Out):
    slice: str
    kind: Literal["pass_drop", "escalation_rise"]
    n: int
    baseline: int
    candidate: int


class ComparisonLatency(_Out):
    baseline_p95_ms: int | None
    candidate_p95_ms: int | None
    ratio_permille: int | None
    state: Literal["measured", "unknown"]


class ComparisonCost(_Out):
    basis: Literal["measured", "estimated", "unknown"]
    baseline_micro_paise: int | None
    candidate_micro_paise: int | None
    ratio_permille: int | None
    label: str


class BenchmarkComparisonOut(BenchmarkComparisonItem):
    source: Literal["synthetic_offline"] = "synthetic_offline"
    label: Literal["Synthetic, advisory"] = "Synthetic, advisory"
    unit: Literal["case"]
    gates: ComparisonGates | None
    paired: Paired | None
    cells: list[Cell]
    slice_harm: list[SliceHarm]
    latency: ComparisonLatency | None
    cost: ComparisonCost | None


def _benchmark_root() -> str | None:
    return get_settings().benchmark_results_dir or None


def _benchmark_page(state, unreadable=0, runs=(), comparisons=()) -> BenchmarkRunsPage:
    return BenchmarkRunsPage(
        state=state,
        unreadable_count=unreadable,
        runs=[BenchmarkRunItem(**benchmark_results.run_summary(r)) for r in runs],
        comparisons=[
            BenchmarkComparisonItem(**benchmark_results.comparison_summary(c)) for c in comparisons
        ],
    )


@router.get("/benchmark-runs")
def benchmark_runs(
    actor: str = Depends(require_platform),
    engine: Engine = Depends(get_platform_engine),
) -> BenchmarkRunsPage:
    """Stored benchmark runs and comparisons; unreadable files are counted, never shown as zeros."""
    _audit(engine, actor, BENCHMARK_RUNS_ROUTE)  # first; its transaction closes before any read
    root = _benchmark_root()
    if root is None:
        return _benchmark_page("not_configured")
    try:
        runs, comparisons, unreadable = benchmark_results.load_all(root)
    except FileNotFoundError:
        return _benchmark_page("not_configured")
    state = "ok" if runs or comparisons else "empty"
    return _benchmark_page(state, unreadable, runs, comparisons)


@router.get("/benchmark-comparisons/{comparison_id}")
def benchmark_comparison(
    comparison_id: str,
    actor: str = Depends(require_platform),
    engine: Engine = Depends(get_platform_engine),
) -> BenchmarkComparisonOut:
    """One comparison with its cells. A bad, missing or tampered ID is the same 404."""
    _audit(engine, actor, BENCHMARK_COMPARISON_ROUTE)
    root = _benchmark_root()
    if root is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, COMPARISON_NOT_FOUND)
    try:
        value = benchmark_results.load_comparison(root, comparison_id)
    except (benchmark_results.NotFound, FileNotFoundError):
        raise HTTPException(status.HTTP_404_NOT_FOUND, COMPARISON_NOT_FOUND) from None
    return BenchmarkComparisonOut(**{k: v for k, v in value.items() if k not in ("schema", "kind")})
