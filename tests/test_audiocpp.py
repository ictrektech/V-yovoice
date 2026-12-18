from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import numpy as np

from vvoice.audiocpp import AudioCppRecognizer
from vvoice.runtime import RuntimeRegistry
from vvoice.transcript import normalize_transcript


def test_normalize_transcript_strips_leaked_asr_text_prefix() -> None:
    parsed = normalize_transcript({"text": " language Chinese<asr_text>你好世界。"}, 1.5)
    assert parsed["text"] == "你好世界。"
    parsed2 = normalize_transcript({"text": "<asr_text>hello"}, 1.0)
    assert parsed2["text"] == "hello"


def test_audiocpp_recognizer_posts_task_and_closes(tmp_path: Path, monkeypatch) -> None:
    captured: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')

        def do_POST(self):
            length = int(self.headers["Content-Length"])
            body = json.loads(self.rfile.read(length))
            assert Path(body["request"]["audio"]).is_file()
            captured.append(body)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"text": "测试结果", "language": "Chinese"}).encode("utf-8"))

        def log_message(self, *args):
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    class FakeProc:
        returncode = None
        stderr = None

        def __init__(self):
            self.terminated = False

        def poll(self):
            return 0 if self.terminated else None

        def terminate(self):
            self.terminated = True

        def wait(self, timeout=None):
            return 0

        def kill(self):
            self.terminated = True

    fake_bin = tmp_path / "audiocpp_server"
    fake_bin.write_text("#!/bin/sh\n")
    fake_proc = FakeProc()
    monkeypatch.setattr("vvoice.audiocpp._free_port", lambda: server.server_address[1])
    monkeypatch.setattr("vvoice.audiocpp.subprocess.Popen", lambda *a, **kw: fake_proc)

    try:
        rec = AudioCppRecognizer("/models/qwen3.gguf", "qwen3_asr", "cuda", 4, server_bin=str(fake_bin))
        out = rec.transcribe(np.zeros(1600, dtype=np.float32), 16000, language="Chinese", hotwords=["专名"])
        assert out == {"text": "测试结果", "lang": "Chinese"}
        assert captured[0]["request"]["options"] == {
            "audio_chunk_mode": "none",
            "return_timestamps": "false",
            "language": "Chinese",
            "context": "专名",
        }
        reg = RuntimeRegistry()
        reg._items["asr:qwen3-asr-1.7b:{}"] = rec
        reg.unload("qwen3-asr-1.7b")
        assert fake_proc.terminated is True
    finally:
        server.shutdown()
        server.server_close()
