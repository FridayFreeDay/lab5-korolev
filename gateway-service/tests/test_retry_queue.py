import asyncio

from src.errors import ServiceUnavailableError
from src.retry_queue import RetryQueue


def _flaky(failures):
    calls = []

    async def task():
        calls.append(1)
        if len(calls) <= failures:
            raise ServiceUnavailableError("Bonus Service")

    return task, calls


def test_task_is_retried_until_success():
    queue = RetryQueue(retry_interval=0)
    task, calls = _flaky(failures=2)

    async def scenario():
        queue.put("update rating", task)
        for _ in range(3):
            await queue.process_next()

    asyncio.run(scenario())

    assert len(calls) == 3
    assert queue.size == 0


def test_failed_task_stays_in_queue():
    queue = RetryQueue(retry_interval=0)
    task, calls = _flaky(failures=10)

    async def scenario():
        queue.put("update rating", task)
        await queue.process_next()

    asyncio.run(scenario())

    assert len(calls) == 1
    assert queue.size == 1


def test_task_with_unexpected_error_is_dropped():
    queue = RetryQueue(retry_interval=0)

    async def broken():
        raise ValueError("bug")

    async def scenario():
        queue.put("broken", broken)
        await queue.process_next()

    asyncio.run(scenario())

    assert queue.size == 0
