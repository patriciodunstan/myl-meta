import math

import pytest

from myl_meta.client.ratelimit import RateLimiter


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def test_first_call_does_not_sleep():
    slept = []
    limiter = RateLimiter(1.0, clock=FakeClock(), sleep=slept.append)
    limiter.wait()
    assert slept == []


def test_second_immediate_call_sleeps_the_remaining_interval():
    clock = FakeClock()
    slept = []
    limiter = RateLimiter(2.0, clock=clock, sleep=slept.append)
    limiter.wait()
    clock.now = 0.1
    limiter.wait()
    assert slept == [0.4]


def test_no_sleep_when_enough_time_already_passed():
    clock = FakeClock()
    slept = []
    limiter = RateLimiter(1.0, clock=clock, sleep=slept.append)
    limiter.wait()
    clock.now = 5.0
    limiter.wait()
    assert slept == []


@pytest.mark.parametrize("bad_rate", [0, -1, math.inf, -math.inf, math.nan])
def test_rejects_a_rate_that_cannot_produce_a_positive_finite_interval(bad_rate):
    """0, negatives, inf and nan would all collapse the interval to ~0 and
    silently disable limiting against the live API (see graphql client) --
    each must raise instead."""
    with pytest.raises(ValueError):
        RateLimiter(bad_rate)


def test_rejects_missing_rate_when_not_unlimited():
    with pytest.raises(ValueError):
        RateLimiter()


def test_unlimited_is_the_explicit_opt_out_for_disabling_the_limit():
    clock = FakeClock()
    slept = []
    limiter = RateLimiter(unlimited=True, clock=clock, sleep=slept.append)
    limiter.wait()
    clock.now = 0.0
    limiter.wait()
    assert slept == []
