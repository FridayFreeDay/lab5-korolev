from src.circuit_breaker import CircuitBreaker, CircuitState

THRESHOLD = 3
OPEN_TIMEOUT = 5.0


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def _breaker(clock):
    return CircuitBreaker(failure_threshold=THRESHOLD, open_timeout=OPEN_TIMEOUT, clock=clock)


def _fail(breaker, times):
    for _ in range(times):
        breaker.record_failure()


def test_new_breaker_is_closed_and_allows_requests():
    breaker = _breaker(FakeClock())

    assert breaker.state == CircuitState.CLOSED
    assert breaker.allow_request()


def test_stays_closed_below_threshold():
    breaker = _breaker(FakeClock())

    _fail(breaker, THRESHOLD - 1)

    assert breaker.state == CircuitState.CLOSED
    assert breaker.allow_request()


def test_opens_after_threshold_failures():
    breaker = _breaker(FakeClock())

    _fail(breaker, THRESHOLD)

    assert breaker.state == CircuitState.OPEN
    assert not breaker.allow_request()


def test_success_resets_failure_counter():
    breaker = _breaker(FakeClock())

    _fail(breaker, THRESHOLD - 1)
    breaker.record_success()
    _fail(breaker, THRESHOLD - 1)

    assert breaker.state == CircuitState.CLOSED


def test_becomes_half_open_after_timeout_and_lets_one_probe_through():
    clock = FakeClock()
    breaker = _breaker(clock)
    _fail(breaker, THRESHOLD)

    clock.now += OPEN_TIMEOUT

    assert breaker.state == CircuitState.HALF_OPEN
    assert breaker.allow_request()
    assert not breaker.allow_request()


def test_successful_probe_closes_breaker():
    clock = FakeClock()
    breaker = _breaker(clock)
    _fail(breaker, THRESHOLD)
    clock.now += OPEN_TIMEOUT
    breaker.allow_request()

    breaker.record_success()

    assert breaker.state == CircuitState.CLOSED


def test_failed_probe_reopens_breaker_for_another_timeout():
    clock = FakeClock()
    breaker = _breaker(clock)
    _fail(breaker, THRESHOLD)
    clock.now += OPEN_TIMEOUT
    breaker.allow_request()

    breaker.record_failure()

    assert breaker.state == CircuitState.OPEN
    clock.now += OPEN_TIMEOUT - 1
    assert not breaker.allow_request()
