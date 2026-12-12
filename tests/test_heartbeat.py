"""Exercise the worker task group, including cancellation and cleanup after retry failure."""

import asyncio
import logging
import socket
from unittest.mock import AsyncMock, MagicMock

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from apps.worker import main as worker


@pytest.mark.parametrize("recover", [True, False], ids=["recovery-resets-budget", "exhaustion"])
def test_worker_heartbeat(monkeypatch, caplog, recover):
    cache = AsyncMock()
    delays = []
    success = asyncio.Event()

    async def wait_for_heartbeat(factory):
        await success.wait()
        raise StopIterationForTest()

    async def clock(delay):
        delays.append(delay)
        if len(delays) == 5:
            success.set()
            await asyncio.Event().wait()

    class StopIterationForTest(Exception):
        pass

    cache.set.side_effect = (
        [RedisConnectionError(), RedisTimeoutError(), True, RedisConnectionError(), True]
        if recover
        else [RedisTimeoutError() for _ in range(5)]
    )
    engine = AsyncMock()
    factory = MagicMock(kw={"bind": engine})
    monkeypatch.setattr(worker, "sessions_for", lambda _: factory)
    monkeypatch.setattr(worker, "Settings", MagicMock())
    monkeypatch.setattr(worker.Redis, "from_url", lambda *a, **kw: cache)
    monkeypatch.setattr(worker, "prepare_batch", wait_for_heartbeat)
    monkeypatch.setattr("prometheus_client.start_http_server", lambda port: None)
    monkeypatch.setattr(worker.asyncio, "sleep", clock)
    caplog.set_level(logging.INFO, logger="axi.worker")
    with pytest.raises(ExceptionGroup) as errors:
        asyncio.run(asyncio.wait_for(worker.main(), timeout=4))
    assert len(errors.value.exceptions) == 1
    assert isinstance(
        errors.value.exceptions[0], StopIterationForTest if recover else RedisTimeoutError
    )
    assert cache.set.await_count == 5
    cache.set.assert_awaited_with("axi:worker:heartbeat:" + socket.gethostname(), "ready", ex=60)
    assert delays == ([1, 2, 15, 1, 15] if recover else [1, 2, 4, 8])
    assert caplog.text.count("heartbeat.recovered") == (2 if recover else 0)
    assert caplog.text.count("heartbeat.retry_exhausted") == (0 if recover else 1)
    cache.aclose.assert_awaited_once()
    engine.dispose.assert_awaited_once()
