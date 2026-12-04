import time
from collections.abc import Callable
from enum import StrEnum


class CircuitState(StrEnum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


class CircuitBreaker:
    """Circuit Breaker для одного сервиса, статистика хранится в памяти шлюза.

    * CLOSED — запросы идут в сервис, отказы подряд считаются;
    * OPEN — после `failure_threshold` отказов подряд запросы в сервис не идут,
      вызывающий сразу получает fallback;
    * HALF_OPEN — через `open_timeout` секунд пропускается один пробный запрос:
      успех закрывает breaker, отказ снова открывает его на `open_timeout`.
    """

    def __init__(
        self,
        failure_threshold: int,
        open_timeout: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._failure_threshold = failure_threshold
        self._open_timeout = open_timeout
        self._clock = clock
        self._failures = 0
        self._opened_at: float | None = None

    @property
    def state(self) -> CircuitState:
        if self._opened_at is None:
            return CircuitState.CLOSED
        if self._clock() - self._opened_at >= self._open_timeout:
            return CircuitState.HALF_OPEN
        return CircuitState.OPEN

    def allow_request(self) -> bool:
        state = self.state
        if state == CircuitState.HALF_OPEN:
            # Пробный запрос один: до его результата остальные получают fallback.
            self._opened_at = self._clock()
            return True
        return state == CircuitState.CLOSED

    def record_success(self) -> None:
        self._failures = 0
        self._opened_at = None

    def record_failure(self) -> None:
        self._failures += 1
        if self._failures >= self._failure_threshold:
            self._opened_at = self._clock()
