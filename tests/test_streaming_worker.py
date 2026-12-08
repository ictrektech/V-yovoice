from __future__ import annotations

import asyncio
import os
import textwrap

import numpy as np
import pytest

from vvoice.streaming_worker import streaming_worker


pytestmark = pytest.mark.skipif(os.name != "posix", reason="requires Unix descriptor passing")


@pytest.fixture
def spawned_worker(monkeypatch):
    start_process = asyncio.create_subprocess_exec
    processes = []
    script = textwrap.dedent("""
        import sys
        import time
        from contextlib import nullcontext
        from vvoice import streaming_worker as worker

        worker.online_session = lambda *_: nullcontext((None, []))

        def feed(_, audio, samples, rate, partials):
            if rate == 1:
                time.sleep(30)
            audio.extend(samples.tolist())
            return {'samples': len(audio)} if partials else None

        worker.feed_online_chunk = feed
        worker.finish_online_stream = lambda _, audio: {'samples': audio}
        worker._run(int(sys.argv[1]))
    """)

    async def start(executable, *args, **kwargs):
        process = await start_process(executable, "-c", script, args[-1], **kwargs)
        processes.append(process)
        return process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", start)
    return processes


@pytest.mark.asyncio
async def test_streaming_worker_keeps_partial_and_final_results_and_exits(spawned_worker):
    async with streaming_worker("zipformer-en-streaming", ["hello"], 1.5) as worker:
        assert await worker.feed(np.array([0.25, -0.5], dtype=np.float32), 16000) is None
        assert await worker.feed(np.array([0.75], dtype=np.float32), 16000, True) == {"samples": 3}
        assert await worker.finish() == {"samples": [0.25, -0.5, 0.75]}
    process, = spawned_worker
    assert process.returncode == 0


@pytest.mark.asyncio
async def test_cancelled_stream_reaps_worker_before_returning(spawned_worker):
    feeding = asyncio.Event()

    async def recognize():
        async with streaming_worker("zipformer-en-streaming", [], None) as worker:
            feeding.set()
            await worker.feed(np.array([0.25], dtype=np.float32), 1)

    running = asyncio.create_task(recognize())
    await asyncio.wait_for(feeding.wait(), timeout=5)
    running.cancel()
    await asyncio.sleep(0.05)
    running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(running, timeout=5)
    process, = spawned_worker
    assert process.returncode is not None
