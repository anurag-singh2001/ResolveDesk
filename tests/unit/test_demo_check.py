"""Demo preflight check logic (scripts/demo_check.py) with fakes: no database, no network.

Tenant-neutral: businesses are placeholders, settings come from each vertical pack's defaults.
"""

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app.core.verticals import load_pack
from app.engine.eligibility import FairUse
from scripts import demo_check as dc

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
PACKS = sorted(p.stem for p in Path("verticals").glob("*.yaml"))


def facts(**kw) -> dc.TenantFacts:
    base = dict(
        business="biz",
        latest_order_at=NOW - timedelta(hours=3),
        orders_window=500,
        demo_customers=2,
        customers_found=2,
        unused_late=[3, 0],
        unused_missing=[2, 1],
        fair_use=[FairUse(0, 3), FairUse(1, 3)],
        stuck_cases=0,
        unsettled_refunds=0,
    )
    return dc.TenantFacts(**{**base, **kw})


def by_name(checks):
    return {c.name: c for c in checks}


def pack_settings(pack: str) -> dict:
    return {k: v.default for k, v in load_pack(pack).settings.items()}


def test_healthy_tenant_passes_everything():
    checks = dc.tenant_checks(facts(), NOW)
    assert {c.status for c in checks} == {"PASS"}
    assert dc.exit_code(checks) == 0


def test_stale_data_warns_and_empty_window_fails():
    stale = dc.freshness_check(facts(latest_order_at=NOW - timedelta(days=80)), NOW)
    assert stale.status == "WARN" and "80 day(s)" in stale.detail and stale.hint
    empty = dc.freshness_check(
        facts(latest_order_at=NOW - timedelta(days=80), orders_window=0), NOW
    )
    assert empty.status == "FAIL" and "will be empty" in empty.detail
    assert dc.freshness_check(facts(latest_order_at=None, orders_window=0), NOW).status == "FAIL"


@pytest.mark.parametrize(
    ("counts", "status"), [([0, 0], "FAIL"), ([1, 0], "WARN"), ([0, 2], "PASS"), ([], "FAIL")]
)
def test_unused_order_thresholds(counts, status):
    checks = by_name(dc.tenant_checks(facts(unused_late=counts, unused_missing=counts), NOW))
    assert checks["unused late order"].status == status
    assert checks["unused missing-item order"].status == status


def test_missing_item_hint_names_the_fixture_script():
    check = by_name(dc.tenant_checks(facts(unused_missing=[0, 0]), NOW))[
        "unused missing-item order"
    ]
    assert "seed_missing_item_orders" in check.hint


@pytest.mark.parametrize(
    ("usage", "status"),
    [
        ([FairUse(0, 3), FairUse(1, 3)], "PASS"),
        ([FairUse(2, 3), FairUse(0, 3)], "WARN"),
        ([FairUse(3, 3), FairUse(0, 3)], "FAIL"),
        ([FairUse(5, 3)], "FAIL"),
        ([], "WARN"),
    ],
)
def test_fair_use_room(usage, status):
    check = dc.fair_use_check(facts(fair_use=usage))
    assert check.status == status
    if usage:
        assert f"c1={usage[0].grants_30d}/{usage[0].max_grants_30d}" in check.detail


def test_stuck_cases_and_unsettled_refunds_fail():
    assert dc.stuck_check(facts(stuck_cases=1)).status == "FAIL"
    check = dc.stuck_check(facts(unsettled_refunds=2))
    assert check.status == "FAIL" and "make sweep" in check.hint
    assert dc.stuck_check(facts()).status == "PASS"


def test_missing_demo_customers_are_reported():
    assert dc.customers_check(facts()) is None
    assert dc.customers_check(facts(customers_found=1)).status == "WARN"
    assert dc.customers_check(facts(customers_found=0)).status == "FAIL"


def row(
    settings, minutes_late, *, cause=None, short=False, customer=0, completed=True, source=None
):
    placed = NOW - timedelta(days=2)
    promised = placed + timedelta(minutes=30)
    return dc.OrderRow(
        customer_no=customer,
        settings=settings,
        placed_at=placed,
        promised_at=promised,
        completed_at=promised + timedelta(minutes=minutes_late) if completed else None,
        delay_cause=cause,
        short_items=short,
        source=source,
    )


def remedy_threshold(settings: dict) -> int:
    tiers = [t for t in settings["late_delivery_tiers"] if t["remedy"] != "apology"]
    return min(t["min_minutes_late"] for t in tiers)


@pytest.mark.parametrize("pack", PACKS)
def test_late_uses_the_resolver_tiers(pack):
    s = pack_settings(pack)
    first = remedy_threshold(s)
    assert dc.is_late_with_remedy(row(s, first))
    assert not dc.is_late_with_remedy(row(s, first - 1))  # apology tier only
    assert not dc.is_late_with_remedy(row(s, 0))
    assert not dc.is_late_with_remedy(row(s, first + 60, completed=False))
    excluded = s["late_delivery_excluded_causes"][0]
    assert not dc.is_late_with_remedy(row(s, first + 60, cause=excluded))


@pytest.mark.parametrize("pack", PACKS)
def test_count_unused_per_customer(pack):
    s = pack_settings(pack)
    late = remedy_threshold(s) + 5
    rows = [
        row(s, late, customer=0),
        row(s, late, customer=0, short=True),
        row(s, 0, customer=1, short=True),
    ]
    assert dc.count_unused(rows, 2) == ([2, 0], [1, 1])


def settings_ns(**kw):
    base = dict(
        engine_mode="agents",
        llm_provider="gemini",
        llm_classifier_provider="groq",
        llm_fallback_provider="groq",
        gemini_api_key=SecretStr("gm-SECRET-123"),
        groq_api_key=SecretStr("gq-SECRET-456"),
        ollama_base_url="http://localhost:11434",
        app_env="dev",
    )
    return SimpleNamespace(**{**base, **kw})


def test_llm_config_never_prints_keys():
    s = settings_ns()
    check = dc.llm_config_check(s)
    assert check.status == "PASS"
    out = dc.render([check])
    assert "SECRET" not in out and "localhost" not in out
    assert "main gemini: yes" in out


def test_llm_config_missing_primary_fails_missing_fallback_warns():
    assert dc.llm_config_check(settings_ns(gemini_api_key=None)).status == "FAIL"
    s = settings_ns(llm_fallback_provider="gemini", llm_provider="groq", gemini_api_key=None)
    assert dc.llm_config_check(s).status == "WARN"
    assert dc.llm_config_check(settings_ns(gemini_api_key=SecretStr(""))).status == "FAIL"


def test_deterministic_engine_mode_warns():
    check = dc.llm_config_check(settings_ns(engine_mode="deterministic"))
    assert check.status == "WARN" and "ENGINE_MODE=agents" in check.hint


def test_probe_calls_each_model_once_and_hides_error_text():
    calls = []

    def call(role, provider):
        calls.append((role, provider))
        if provider == "groq":
            raise RuntimeError("401 for key gq-SECRET-456 at https://api.example")

    checks = dc.probe_checks(settings_ns(), call)
    # main->gemini, classifier->groq, fallback->groq (main role): three distinct pairs
    assert calls == [("main", "gemini"), ("classifier", "groq"), ("main", "groq")]
    assert [c.status for c in checks] == ["PASS", "FAIL", "FAIL"]
    out = dc.render(checks)
    assert "SECRET" not in out and "example" not in out and "RuntimeError" in out


def test_probe_skips_providers_without_config():
    calls = []
    dc.probe_checks(settings_ns(groq_api_key=None), lambda r, p: calls.append((r, p)))
    assert calls == [("main", "gemini")]


def test_no_probe_means_no_provider_call(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("network call without --probe")

    monkeypatch.setattr(dc, "_probe_call", boom)
    monkeypatch.setattr(dc, "db_checks", lambda engine, folders, now: [])
    code, checks = dc.run([], engine=object(), folders=[], now=NOW)
    assert not any(c.name.startswith("LLM probe") for c in checks)


def test_chaos_and_clock_state():
    assert dc.chaos_clock_check("dev").status == "WARN"
    assert "Reset" in dc.chaos_clock_check("dev").hint
    assert dc.chaos_clock_check("prod").status == "PASS"


def test_role_check():
    assert dc.role_check(False, False).status == "PASS"
    assert dc.role_check(False, True).status == "FAIL"
    assert dc.role_check(True, False).status == "FAIL"


def test_render_table_and_exit_code():
    checks = [
        dc.Check("biz", "a", "PASS", "ok"),
        dc.Check("biz", "b", "WARN", "meh", "do x"),
        dc.Check("-", "c", "FAIL", "bad", "do y"),
    ]
    out = dc.render(checks)
    assert out.splitlines()[0].startswith("STATUS")
    assert "fix: do x" in out and "fix: do y" in out
    assert out.splitlines()[-1] == "1 pass, 1 warn, 1 fail"
    assert dc.exit_code(checks) == 1
    assert dc.exit_code(checks[:2]) == 0


def test_output_has_counts_only():
    """Details are built from numbers: no emails, phones or order references."""
    out = dc.render(dc.tenant_checks(facts(), NOW))
    assert "@" not in out
    assert not re.search(r"\d{10}", out)


def test_db_failure_is_reported_without_details(monkeypatch, tmp_path):
    folder = Path("tenants") / sorted(p.name for p in Path("tenants").iterdir() if p.is_dir())[0]

    class Boom:
        def __enter__(self):
            raise ConnectionError("postgresql://user:pw@host/db")

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(dc, "read_only_tenant_session", lambda tid, engine: Boom())
    checks = dc.db_checks(object(), [folder], NOW)
    assert [c.status for c in checks] == ["FAIL"]
    assert "pw@" not in dc.render(checks) and "ConnectionError" in checks[0].detail


def test_a_role_that_bypasses_rls_stops_before_any_tenant_read(monkeypatch):
    names = sorted(p.name for p in Path("tenants").iterdir() if p.is_dir())
    folders = [Path("tenants") / n for n in names]

    class Result:
        def one(self):
            return (False, True)  # not superuser, but BYPASSRLS

    class FakeSession:
        def execute(self, *a, **k):
            return Result()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    reads = []
    monkeypatch.setattr(dc, "read_only_tenant_session", lambda tid, engine: FakeSession())
    monkeypatch.setattr(dc, "gather_tenant", lambda *a, **k: reads.append(a))
    checks = dc.db_checks(object(), folders, NOW)
    assert [c.status for c in checks] == ["FAIL"] and reads == []


def test_script_issues_no_writes():
    """A static guard on top of the READ ONLY transaction."""
    src = Path(dc.__file__).read_text(encoding="utf-8")
    for pattern in (r"session\.(add|add_all|merge|flush|commit|delete)\(",
                    r"\binsert\(", r"\bupdate\(", r"\bdelete\("):  # fmt: skip
        assert not re.search(pattern, src), pattern


# ---------------------------------------------------------------- growth signal (S22)


@pytest.mark.parametrize(
    ("growth", "status"),
    [
        (dc.GrowthFacts(enabled=True, locations=3, flagged=1), "PASS"),
        (dc.GrowthFacts(enabled=True, locations=3, flagged=0), "WARN"),
        (dc.GrowthFacts(enabled=True, locations=0, flagged=0), "WARN"),
        (dc.GrowthFacts(enabled=False), "N/A"),
    ],
)
def test_growth_signal_check(growth, status):
    check = by_name(dc.tenant_checks(facts(growth=growth), NOW))["growth signal"]
    assert check.status == status
    if status == "WARN":
        assert check.detail.startswith("no growth signal")
        assert "make demo-refresh" in check.hint
    if status == "PASS":
        assert check.detail == "1 of 3 location(s) flagged by the repeat-rate signal"


def test_growth_check_absent_when_not_gathered():
    assert "growth signal" not in by_name(dc.tenant_checks(facts(), NOW))


def test_growth_na_does_not_fail_and_is_counted_apart():
    checks = dc.tenant_checks(facts(growth=dc.GrowthFacts(enabled=False)), NOW)
    assert dc.exit_code(checks) == 0
    assert dc.render(checks).splitlines()[-1].endswith(", 1 n/a")


class _FlagSession:
    def __init__(self, enabled):
        self.enabled = enabled

    def scalar(self, *a, **k):
        return self.enabled


def _reading(flagged: bool):
    return SimpleNamespace(flagged=flagged)


def test_gather_growth_reuses_the_signal_reads(monkeypatch):
    calls = []
    as_of = NOW - timedelta(hours=12)

    def fake_as_of(session, tid, now):
        calls.append(("as_of", tid, now))
        return as_of

    def fake_readings(session, tid, at):
        calls.append(("readings", tid, at))
        return [_reading(True), _reading(False), _reading(True)]

    monkeypatch.setattr(dc.growth_signals, "data_as_of", fake_as_of)
    monkeypatch.setattr(dc.growth_signals, "readings", fake_readings)
    tid = dc.uuid.uuid4()
    got = dc.gather_growth(_FlagSession(True), tid, NOW)
    assert got == dc.GrowthFacts(enabled=True, locations=3, flagged=2)
    assert calls == [("as_of", tid, NOW), ("readings", tid, as_of)]


@pytest.mark.parametrize("flag", [False, None])  # off, or no flag row at all
def test_gather_growth_skips_reads_when_flag_off(monkeypatch, flag):
    def boom(*a, **k):
        raise AssertionError("signal read with growth off")

    monkeypatch.setattr(dc.growth_signals, "data_as_of", boom)
    monkeypatch.setattr(dc.growth_signals, "readings", boom)
    assert dc.gather_growth(_FlagSession(flag), dc.uuid.uuid4(), NOW) == dc.GrowthFacts(False)


def test_db_checks_add_the_growth_row_from_the_same_session(monkeypatch):
    folder = Path("tenants") / sorted(p.name for p in Path("tenants").iterdir() if p.is_dir())[0]
    sessions = []

    class Result:
        def one(self):
            return (False, False)

    class FakeSession:
        def execute(self, *a, **k):
            return Result()

        def __enter__(self):
            sessions.append(self)
            return self

        def __exit__(self, *a):
            return False

    seen = []
    monkeypatch.setattr(dc, "read_only_tenant_session", lambda tid, engine: FakeSession())
    monkeypatch.setattr(dc, "gather_tenant", lambda session, business, emails, now: facts())

    def fake_growth(session, tid, now):
        seen.append(session)
        return dc.GrowthFacts(enabled=True, locations=2, flagged=0)

    monkeypatch.setattr(dc, "gather_growth", fake_growth)
    checks = by_name(dc.db_checks(object(), [folder], NOW))
    assert checks["growth signal"].status == "WARN"
    assert seen == sessions  # one read-only session per tenant, shared


@pytest.mark.parametrize("pack", PACKS)
def test_delivery_app_orders_are_not_ready_for_refund_flows(pack):
    """Uses the refund rule's own channel test, so a source added by setting counts too."""
    s = {**pack_settings(pack), "aggregator_order_sources": ["NewApp"]}
    late = remedy_threshold(s) + 5
    floor = sorted(dc_floor())[0]
    rows = [
        row(s, late, customer=0, short=True),  # own channel: counts
        row(s, late, customer=0, short=True, source=floor.upper()),  # floor delivery app
        row(s, late, customer=1, short=True, source=" newapp "),  # added by setting
        row(s, late, customer=1, source="web"),
    ]
    assert dc.count_unused(rows, 2) == ([1, 1], [1, 0])
    assert dc.count_delivery_app(rows, 2) == [1, 1]


def dc_floor():
    from app.engine.eligibility import AGGREGATOR_SOURCES_FLOOR

    return AGGREGATOR_SOURCES_FLOOR


def test_delivery_app_count_is_reported_apart():
    checks = by_name(dc.tenant_checks(facts(unused_aggregator=[2, 0]), NOW))
    info = checks["unused delivery-app orders"]
    assert info.status == "PASS" and "c1=2, c2=0" in info.detail
    assert "unused delivery-app orders" not in by_name(dc.tenant_checks(facts(), NOW))
