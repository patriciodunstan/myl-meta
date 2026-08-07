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
