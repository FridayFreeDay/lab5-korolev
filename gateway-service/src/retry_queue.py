import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from src.errors import ServiceUnavailableError

logger = logging.getLogger(__name__)

RetryTask = Callable[[], Awaitable[object]]


@dataclass(frozen=True)
class _Job:
    description: str
    task: RetryTask
    ready_at: float
    attempt: int = 1


class RetryQueue:
    """Очередь отложенных запросов шлюза (in-memory, на asyncio.Queue).

    Задача, упавшая из-за недоступности сервиса, возвращается в конец очереди
    и повторяется не раньше чем через `retry_interval` секунд, пока не пройдёт.
    """

    def __init__(self, retry_interval: float) -> None:
        self._retry_interval = retry_interval
        self._queue: asyncio.Queue[_Job] = asyncio.Queue()

    @property
    def size(self) -> int:
        return self._queue.qsize()

    def put(self, description: str, task: RetryTask) -> None:
        logger.warning("Отложено до восстановления сервиса: %s", description)
        self._queue.put_nowait(self._schedule(_Job(description, task, 0.0)))

    def clear(self) -> None:
        self._queue = asyncio.Queue()

    async def run(self) -> None:
        while True:
            await self.process_next()

    async def process_next(self) -> None:
        job = await self._queue.get()
        delay = job.ready_at - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)
        try:
            await job.task()
        except ServiceUnavailableError as error:
            logger.warning(
                "Повтор %d не удался (%s): %s", job.attempt, error, job.description
            )
            retry = _Job(job.description, job.task, 0.0, job.attempt + 1)
            self._queue.put_nowait(self._schedule(retry))
        except Exception:
            logger.exception("Задача удалена из очереди после ошибки: %s", job.description)
        else:
            logger.info("Отложенная задача выполнена: %s", job.description)

    def _schedule(self, job: _Job) -> _Job:
        return _Job(
            job.description, job.task, time.monotonic() + self._retry_interval, job.attempt
        )
