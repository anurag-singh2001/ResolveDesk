"""A demo clock step moves only from the offset the caller saw (S27.4)."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

import app.api.deps as deps

HOUR = timedelta(hours=1)


@pytest.fixture(autouse=True)
def _reset():
    deps.reset_clock()
    yield
    deps.reset_clock()


def test_a_step_from_an_old_offset_is_refused():
    assert deps.advance_clock(HOUR, expected=timedelta(0)) == HOUR
    with pytest.raises(deps.ClockMoved):
        deps.advance_clock(HOUR, expected=timedelta(0))
    assert deps.clock_offset() == HOUR


def test_the_same_step_sent_many_times_at_once_moves_once():
    def step(_):
        try:
            deps.advance_clock(HOUR, expected=timedelta(0))
        except deps.ClockMoved:
            return 0
        return 1

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(step, range(32))) == 1
    assert deps.clock_offset() == HOUR


def test_a_step_without_an_expected_offset_still_moves():
    deps.advance_clock(HOUR)
    assert deps.advance_clock(HOUR) == 2 * HOUR
