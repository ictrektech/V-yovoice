"""在独立进程内运行 Jetson CUDA 流式识别，结束会话时归还原生运行时的内存。"""
from __future__ import annotations

import asyncio
import json
import os
import socket
import sys
from contextlib import asynccontextmanager, suppress
from struct import Struct
from typing import BinaryIO

import numpy as np

from .runtime import feed_online_chunk, finish_online_stream, online_session


_SIZE = Struct("!I")
_CHUNK = Struct("!IIB")


def _read_packet(stream: BinaryIO) -> dict | None:
    header = stream.read(_SIZE.size)
    if not header:
        return None
    size, = _SIZE.unpack(header)
    return json.loads(stream.read(size))


def _write_packet(stream: socket.socket, result: dict) -> None:
    payload = json.dumps(result, ensure_ascii=False).encode()
    stream.sendall(_SIZE.pack(len(payload)) + payload)


def _recognize(connection: socket.socket) -> None:
    with connection.makefile("rb") as source:
        request = _read_packet(source)
        if request is None:
            return
        with online_session(request["model"], request["phrases"], request["score"]) as (recognizer, stream):
            _write_packet(connection, {"result": None})
            while header := source.read(_CHUNK.size):
                sample_bytes, rate, partials = _CHUNK.unpack(header)
                if sample_bytes == 0:
                    _write_packet(connection, {"result": finish_online_stream(recognizer, stream)})
                    return
                audio = np.frombuffer(source.read(sample_bytes), dtype=np.float32)
                _write_packet(connection, {"result": feed_online_chunk(recognizer, stream, audio, rate, bool(partials))})


def _run(fd: int) -> None:
    with socket.socket(fileno=fd) as connection:
        try:
            _recognize(connection)
        except Exception as exc:
            with suppress(OSError):
                _write_packet(connection, {"error": type(exc).__name__, "detail": str(exc)})


class StreamingWorker:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.reader = reader
        self.writer = writer

    async def _result(self):
        try:
            size, = _SIZE.unpack(await self.reader.readexactly(_SIZE.size))
            reply = json.loads(await self.reader.readexactly(size))
        except asyncio.IncompleteReadError as exc:
            raise RuntimeError("streaming recognizer process exited before returning a result") from exc
        if "error" in reply:
            error = {"FileNotFoundError": FileNotFoundError, "ValueError": ValueError}.get(reply["error"], RuntimeError)
            raise error(reply["detail"])
        return reply["result"]

    async def start(self, model: str, phrases: list[str], score: float | None) -> None:
        payload = json.dumps({"model": model, "phrases": phrases, "score": score}).encode()
        self.writer.write(_SIZE.pack(len(payload)) + payload)
        await self.writer.drain()
        await self._result()

    async def feed(self, samples: np.ndarray, rate: int, partials: bool = False):
        self.writer.write(_CHUNK.pack(samples.nbytes, rate, partials))
        self.writer.write(memoryview(samples).cast("B"))
        await self.writer.drain()
        return await self._result()

    async def finish(self) -> dict:
        self.writer.write(_CHUNK.pack(0, 0, 0))
        await self.writer.drain()
        return await self._result()


async def _reap(start: asyncio.Task, child: socket.socket) -> None:
    try:
        process = await start
    except OSError:
        return
    finally:
        child.close()
    try:
        await asyncio.wait_for(process.wait(), timeout=1.0)
    except asyncio.TimeoutError:
        # 断连或超限后，仍在模型初始化或原生推理的进程可能尚未读到 EOF。
        with suppress(ProcessLookupError):
            process.kill()
        await process.wait()


@asynccontextmanager
async def streaming_worker(model: str, phrases: list[str], score: float | None):
    parent, child = socket.socketpair()
    start = None
    writer = None
    try:
        # 父进程已取得许可。子进程只执行识别，不使用调度凭据。
        env = {key: value for key, value in os.environ.items() if key not in {
            "V_SCHEDULER_BACKEND_CHANNEL_TOKEN", "VVOICE_STUDIO_INTERNAL_TOKEN", "VVOICE_SCHEDULER_CONFIG",
        }}
        env["VVOICE_SCHEDULER_REQUIRED"] = "false"
        start = asyncio.create_task(asyncio.create_subprocess_exec(
            sys.executable, "-m", "vvoice.streaming_worker", str(child.fileno()),
            pass_fds=(child.fileno(),), env=env, stdin=asyncio.subprocess.DEVNULL,
        ))
        await asyncio.shield(start)
        child.close()
        reader, writer = await asyncio.open_connection(sock=parent)
        worker = StreamingWorker(reader, writer)
        await worker.start(model, phrases, score)
        yield worker
    finally:
        if writer is None:
            parent.close()
        else:
            writer.close()
        if start is None:
            child.close()
        else:
            cleanup = asyncio.create_task(_reap(start, child))
            cancelled = False
            while not cleanup.done():
                try:
                    await asyncio.shield(cleanup)
                except asyncio.CancelledError:
                    cancelled = True
            cleanup.result()
            if cancelled:
                raise asyncio.CancelledError


if __name__ == "__main__":
    _run(int(sys.argv[1]))
