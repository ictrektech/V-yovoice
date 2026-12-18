"""audio.cpp 本地推理子进程封装，供 V-yovoice ASR 运行时按需加载与卸载。"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid
import wave
import weakref
from pathlib import Path
from typing import Any

import numpy as np


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _stop_process(proc: subprocess.Popen[bytes] | None, tmp_dir: tempfile.TemporaryDirectory[str] | None) -> None:
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    if proc is not None and proc.stderr is not None:
        proc.stderr.close()
    if tmp_dir is not None:
        tmp_dir.cleanup()


class AudioCppRecognizer:
    """管理单个常驻 audiocpp_server 实例并执行离线语音识别。"""

    def __init__(
        self,
        model_path: str,
        family: str,
        provider: str,
        num_threads: int,
        server_bin: str | None = None,
    ) -> None:
        binary = server_bin or os.getenv("VVOICE_AUDIOCPP_SERVER") or "/opt/vvoice/audiocpp/audiocpp_server"
        if not Path(binary).is_file():
            raise FileNotFoundError(f"audiocpp_server not found: {binary}")

        self._family = family
        self._tmp_dir = tempfile.TemporaryDirectory(prefix="vvoice-audiocpp-")
        self._port = _free_port()
        self._base_url = f"http://127.0.0.1:{self._port}"
        config = {
            "host": "127.0.0.1",
            "port": self._port,
            "backend": "cuda" if provider == "cuda" else "cpu",
            "device": 0,
            "threads": max(1, int(num_threads)),
            "lazy_load": False,
            "max_loaded_models": 1,
            "idle_unload_ms": 0,
            "log_request_body": False,
            "max_request_body_bytes": 1048576,
            "models": [
                {
                    "id": "index",
                    "family": family,
                    "path": model_path,
                    "task": "asr",
                    "mode": "offline",
                    "session_options": {},
                }
            ],
        }
        config_path = Path(self._tmp_dir.name) / "server.json"
        config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")

        self._proc = subprocess.Popen(
            [binary, "--config", str(config_path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        self._finalizer = weakref.finalize(self, _stop_process, self._proc, self._tmp_dir)
        self._wait_ready()

    def _wait_ready(self, timeout_seconds: float = 120.0) -> None:
        deadline = time.monotonic() + timeout_seconds
        health_url = f"{self._base_url}/health"
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                stderr = ""
                if self._proc.stderr is not None:
                    stderr = self._proc.stderr.read().decode("utf-8", errors="replace")[-1000:]
                self.close()
                raise RuntimeError(f"audiocpp_server exited ({self._proc.returncode}): {stderr}")
            try:
                with urllib.request.urlopen(health_url, timeout=2.0) as response:
                    data = json.load(response)
                    if data.get("status") == "ok":
                        return
            except (OSError, ValueError):
                pass
            time.sleep(0.1)
        self.close()
        raise TimeoutError(f"audiocpp_server did not become ready within {timeout_seconds}s")

    def transcribe(
        self,
        samples: np.ndarray,
        sample_rate: int,
        language: str = "",
        hotwords: list[str] | None = None,
    ) -> dict[str, Any]:
        pcm = (np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0) * 32767.0).astype("<i2")
        wav_path = Path(self._tmp_dir.name) / f"{uuid.uuid4().hex}.wav"
        try:
            with wave.open(str(wav_path), "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(int(sample_rate))
                handle.writeframes(pcm.tobytes())

            options: dict[str, str] = {"audio_chunk_mode": "none"}
            if self._family == "qwen3_asr":
                options["return_timestamps"] = "false"
            if language and language != "auto":
                options["language"] = language
            if hotwords:
                options["context"] = ", ".join(hotwords)

            payload = {
                "model": "index",
                "request": {"audio": str(wav_path), "text": "", "options": options},
            }
            req = urllib.request.Request(
                f"{self._base_url}/v1/tasks/run",
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=600.0) as response:
                    out = json.load(response)
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")[:500]
                raise RuntimeError(f"audiocpp_server HTTP {exc.code}: {detail}") from exc
            return {
                "text": str(out.get("text") or "").strip(),
                "lang": str(out.get("language") or "").strip(),
            }
        finally:
            wav_path.unlink(missing_ok=True)

    def close(self) -> None:
        self._finalizer()
