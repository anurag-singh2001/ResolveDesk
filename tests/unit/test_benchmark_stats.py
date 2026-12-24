"""S21.1c: exact statistics for the benchmark comparison are integer-only and reproducible."""

from fractions import Fraction

import pytest

from evals.benchmark import stats

N = 32  # distinct cases in core-v1


@pytest.mark.parametrize(
    ("b", "c", "excludes_zero"),
    [
        # Enough one-sided discordant cases: the interval on the paired delta excludes 0.
        (0, 6, True),
        (1, 8, True),
        (2, 10, True),
        # Small samples stay inconclusive.
        (0, 5, False),
        (2, 7, False),
        (1, 2, False),
        (0, 1, False),
        (0, 0, False),
        (6, 0, False),  # candidate behind: the interval sits below 0
    ],
)
def test_exact_sign_interval_table(b, c, excludes_zero):
    low, high = stats.exact_sign_ci_tenths(b, c, N)
    assert isinstance(low, int) and isinstance(high, int)
    assert low <= stats.delta_tenths(b, c, N) <= high
    assert (low > 0) is excludes_zero


def test_exact_sign_interval_is_symmetric_and_zero_without_discordance():
    assert stats.exact_sign_ci_tenths(0, 0, N) == (0, 0)
    low, high = stats.exact_sign_ci_tenths(2, 7, N)
    assert stats.exact_sign_ci_tenths(7, 2, N) == (-high, -low)


def test_delta_rounds_ties_to_even():
    assert stats.delta_tenths(0, 1, 16) == 62  # 62.5 -> 62
    assert stats.delta_tenths(0, 3, 16) == 188  # 187.5 -> 188
    assert stats.delta_tenths(0, 6, 32) == 188
    assert stats.delta_tenths(3, 0, 16) == -188


@pytest.mark.parametrize(
    ("k", "n", "expected"),
    [(5, 10, (187, 813)), (0, 10, (0, 309)), (10, 10, (691, 1000)), (30, 32, (791, 993))],
)
def test_clopper_pearson_matches_published_bounds(k, n, expected):
    assert stats.proportion_ci_tenths(k, n) == expected


def test_clopper_pearson_bracket_is_exact_fractions():
    low, high = stats.clopper_pearson(5, 10)
    assert isinstance(low, Fraction) and isinstance(high, Fraction)
    assert Fraction(187, 1000) < low < high < Fraction(813, 1000)
    with pytest.raises(ValueError):
        stats.clopper_pearson(3, 2)


@pytest.mark.parametrize(
    ("num", "den", "unknown", "state", "label"),
    [
        (2, 3, False, "too_few", "n=3, too few"),
        (9, 9, True, "too_few", "n=9, too few"),
        (5, 10, False, "low_sample", "50.0% · Low sample (n=10)"),
        (20, 29, False, "low_sample", "69.0% · Low sample (n=29)"),
        (0, 12, False, "zero", "0 of 12"),
        (7, 15, True, "unknown", "Unknown: some results missing (n=15)"),
        (0, 0, False, "unknown", "Unknown (n=0)"),
    ],
)
def test_bmetric_states_by_sample_size(num, den, unknown, state, label):
    m = stats.bmetric(num, den, unknown)
    assert (m["state"], m["label"], m["denominator"]) == (state, label, den)
    if state in ("too_few", "unknown"):
        assert m["percent_tenths"] is None
    if state != "measured" and den < 30:
        assert m["ci_low_tenths"] is None and m["ci_high_tenths"] is None


def test_bmetric_measured_has_an_interval():
    m = stats.bmetric(30, 32)
    assert m["state"] == "measured" and m["percent_tenths"] == 938
    assert (m["ci_low_tenths"], m["ci_high_tenths"]) == (791, 993)
    assert m["label"] == "93.8% · 95% interval 79.1–99.3% (n=32)"


@pytest.mark.parametrize(
    ("f", "n", "label"),
    [
        (0, 33, "0 failures in 33; 95% upper bound about 10%"),
        (0, 32, "0 failures in 32; 95% upper bound about 10%"),
        (0, 3, "0 failures in 3; 95% upper bound about 100%"),
        (0, 100, "0 failures in 100; 95% upper bound about 3%"),
        (1, 32, "1 failures in 32"),
        (0, 0, "0 failures in 0"),
    ],
)
def test_gate_label_never_says_safe(f, n, label):
    assert stats.gate_label(f, n) == label
    assert "safe" not in label.lower()


def test_ratio_permille():
    assert stats.ratio_permille(1220, 1180) == 1034
    assert stats.ratio_permille(0, 0) == 1000
    assert stats.ratio_permille(5, 0) is None
    assert stats.ratio_permille(1250, 1000) == 1250


def test_statistics_are_deterministic():
    first = [stats.exact_sign_ci_tenths(b, c, N) for b in range(4) for c in range(9)]
    again = [stats.exact_sign_ci_tenths(b, c, N) for b in range(4) for c in range(9)]
    assert first == again
    assert all(isinstance(v, int) for pair in first for v in pair)
