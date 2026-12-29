"""audio.cpp 本地推理子进程封装，供 V-yovoice ASR 运行时按需加载与卸载。"""
from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import tempfile
import threading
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
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
    if proc is not None and proc.stderr is not None:
        try:
            proc.stderr.close()
        except OSError:
            pass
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
        *, aligner_path: str | None = None,
    ) -> None:
        binary = server_bin or os.getenv("VVOICE_AUDIOCPP_SERVER") or "/opt/vvoice/audiocpp/audiocpp_server"
        if not Path(binary).is_file():
            raise FileNotFoundError(f"audiocpp_server not found: {binary}")

        self._family = family
        self._tmp_dir = tempfile.TemporaryDirectory(prefix="vvoice-audiocpp-")
        self._port = _free_port()
        self._base_url = f"http://127.0.0.1:{self._port}"
        # 分人模型需要识别与对齐顺序驻留；其他 audio.cpp ASR 保持原单模型非懒加载配置。
        is_diarize = family == "moss_transcribe_diarize"
        has_aligner = bool(aligner_path) and is_diarize
        if is_diarize and not has_aligner:
            self._tmp_dir.cleanup()
            raise ValueError("MOSS requires a Qwen3 forced aligner model path")
        config = {
            "host": "127.0.0.1",
            "port": self._port,
            "backend": "cuda" if provider.startswith("cuda") else "cpu",
            "device": 0,
            "threads": max(1, int(num_threads)),
            "lazy_load": has_aligner,
            "max_loaded_models": 2 if has_aligner else 1,
            "idle_unload_ms": 0 if not has_aligner else 300000,
            "log_request_body": False,
            "max_request_body_bytes": 1048576,
            "ui": False,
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
        if has_aligner:
            config["models"].append({
                "id": "align", "family": "qwen3_forced_aligner", "path": aligner_path,
                "task": "align", "mode": "offline", "session_options": {},
            })
        config_path = Path(self._tmp_dir.name) / "server.json"
        config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")

        self._proc = subprocess.Popen(
            [binary, "--config", str(config_path), "--no-ui"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        self._stderr_tail = bytearray()
        self._stderr_lock = threading.Lock()
        if self._proc.stderr is not None:
            # 持续排空 stderr，避免内核/ggml 日志写满管道后卡死长录音推理。
            threading.Thread(target=self._drain_stderr, args=(self._proc.stderr,), daemon=True).start()
        self._closed = False
        self._finalizer = weakref.finalize(self, _stop_process, self._proc, self._tmp_dir)
        try:
            self._wait_ready()
        except Exception:
            self.close()
            raise

    def _drain_stderr(self, stream) -> None:
        try:
            while True:
                chunk = stream.read(4096)
                if not chunk:
                    break
                with self._stderr_lock:
                    self._stderr_tail.extend(chunk)
                    del self._stderr_tail[:-8192]
        except (OSError, ValueError):
            pass

    def _stderr_text(self) -> str:
        with self._stderr_lock:
            return bytes(self._stderr_tail).decode("utf-8", errors="replace")

    def _wait_ready(self, timeout_seconds: float = 120.0) -> None:
        deadline = time.monotonic() + timeout_seconds
        health_url = f"{self._base_url}/health"
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                self.close()
                raise RuntimeError(f"audiocpp_server exited ({self._proc.returncode}): {self._stderr_text()[-1000:]}")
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
        if self._family == "moss_transcribe_diarize":
            return self._diarize(samples, sample_rate)
        options: dict[str, str] = {"audio_chunk_mode": "none"}
        if self._family == "qwen3_asr":
            options["return_timestamps"] = "false"
        if language and language != "auto":
            options["language"] = language
        if hotwords:
            options["context"] = ", ".join(hotwords)

        out = self._run(samples, sample_rate, "index", {"text": "", "options": options})
        return {"text": str(out.get("text") or "").strip(), "lang": str(out.get("language") or "").strip()}

    def _run(self, samples: np.ndarray, sample_rate: int, model: str, request: dict, timeout: float = 1800.0) -> dict:
        if self._proc.poll() is not None:
            raise RuntimeError(f"audiocpp_server is not running (exit {self._proc.returncode})")
        pcm = (np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0) * 32767.0).astype("<i2")
        wav_path = Path(self._tmp_dir.name) / f"{uuid.uuid4().hex}.wav"
        try:
            with wave.open(str(wav_path), "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(int(sample_rate))
                handle.writeframes(pcm.tobytes())

            payload = {"model": model, "request": {**request, "audio": str(wav_path)}}
            req = urllib.request.Request(
                f"{self._base_url}/v1/tasks/run",
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout) as response:
                    out = json.load(response)
            except urllib.error.HTTPError as exc:
                try:
                    detail = exc.read().decode("utf-8", errors="replace")[:500]
                except OSError:
                    detail = str(exc)
                lowered = detail.lower()
                if any(message in lowered for message in ("out of memory", "failed to allocate", "cuda_error_out_of_memory", "cannot allocate")):
                    # 销毁当前子进程释放其驻留权重与显存，避免下一次重试仍卡在 OOM。
                    self.close()
                    raise RuntimeError("Insufficient memory for inference. Unload other models and retry.") from exc
                if exc.code in {502, 503, 504}:
                    raise RuntimeError(f"audiocpp_server busy or unavailable (HTTP {exc.code}): {detail}") from exc
                raise RuntimeError(f"audiocpp_server HTTP {exc.code}: {detail}") from exc
            except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
                # 请求超时或连接中断说明服务端可能仍在阻塞推理；回收整个子进程，避免残留进程占满显存并卡死后续请求。
                self.close()
                raise RuntimeError(f"audiocpp_server request failed: {exc}") from exc
            if not isinstance(out, dict):
                raise RuntimeError("audiocpp_server returned a non-object JSON response")
            return out
        finally:
            wav_path.unlink(missing_ok=True)

    def _diarize(self, samples: np.ndarray, rate: int) -> dict:
        if rate != 16000:
            raise ValueError("MOSS requires 16 kHz mono PCM")
        budget = max(5120, int(len(samples) / rate * 10) + 512)
        out = self._run(samples, rate, "index", {"text": "", "options": {"max_tokens": str(budget)}})
        segments = []
        groups = []
        labels = {}
        raw_turns = out.get("speaker_turns")
        if raw_turns is None:
            raw_turns = []
        if not isinstance(raw_turns, list):
            raise RuntimeError("Invalid MOSS speaker turns")
        # 内核按输入 WAV 采样率给出 sample 偏移；若响应另带 sample_rate 则按其归一到 16 kHz。
        source_rate = rate
        try:
            if out.get("sample_rate") is not None:
                source_rate = int(out["sample_rate"])
                if source_rate <= 0:
                    source_rate = rate
        except (TypeError, ValueError):
            source_rate = rate

        normalized = []
        for index, row in enumerate(raw_turns):
            if not isinstance(row, dict):
                raise RuntimeError(f"Invalid MOSS speaker turn at index {index}")
            try:
                start_value = float(row["start_sample"])
                end_value = float(row["end_sample"])
            except (KeyError, TypeError, ValueError) as exc:
                raise RuntimeError(f"Invalid MOSS speaker turn timestamps at index {index}") from exc
            if not np.isfinite(start_value) or not np.isfinite(end_value):
                raise RuntimeError(f"Invalid MOSS speaker turn timestamps at index {index}")
            text = str(row.get("text") or "").strip()
            label = str(row.get("speaker_id") or "").strip()
            # 与内核 parse_result 一致：跳过空文本或 end < start 的畸形标记，不因单行格式异常丢弃整段。
            if not text or end_value < start_value:
                continue
            if not label:
                raise RuntimeError(f"MOSS returned an empty speaker ID at index {index}")
            start = min(max(0, round(start_value * rate / source_rate)), len(samples))
            end = min(max(start, round(end_value * rate / source_rate)), len(samples))
            if end <= start:
                continue
            normalized.append((start, index, end, label, text))

        for start, _, end, label, text in sorted(normalized, key=lambda item: (item[0], item[1])):
            speaker = labels.setdefault(label, f"S{len(labels) + 1:02d}")
            segment = {"id": len(segments), "speaker": speaker, "text": text,
                       "start": round(start / rate, 3), "end": round(end / rate, 3)}
            segments.append(segment)
            # 相邻发言间隔不超过 30 秒且合并后窗口不超过对齐器单组时长预算时归为一组。
            if not groups or start - groups[-1][1] > 30 * rate or end - groups[-1][0] > 30 * rate:
                groups.append([start, end, []])
            groups[-1][1] = max(groups[-1][1], end)
            groups[-1][2].append(segment)
        if not segments and str(out.get("text") or "").strip():
            raise RuntimeError("MOSS returned text without speaker turns")

        words = self._align_groups(samples, rate, groups)
        return {"text": "\n".join(segment["text"] for segment in segments), "segments": segments,
                "words": words, "lang": str(out.get("language") or "").strip()}

    def _align_groups(self, samples: np.ndarray, rate: int, groups: list) -> list[dict[str, Any]]:
        words = []
        for start, end, turns in groups:
            left, right = max(0, start - 3200), min(len(samples), end + 3200)
            text = _join_alignment_text(turns)
            if not text or right - left < rate // 10:
                continue
            language = _align_language(text)
            if language:
                try:
                    aligned = self._run(samples[left:right], rate, "align", {
                        "text": text, "language": language, "options": {"clamp_timestamps_to_audio": "true"},
                    })
                except RuntimeError as exc:
                    message = str(exc).lower()
                    # 资源不足或服务端子进程不可用属于致命错误，不能吞掉伪装成成功。
                    if any(mark in message for mark in ("out of memory", "insufficient memory", "not running", "request failed", "http 503")):
                        raise
                    aligned = {}
            else:
                aligned = {}
            group_words = []
            raw_words = aligned.get("words")
            if isinstance(raw_words, list):
                for word in raw_words:
                    if not isinstance(word, dict):
                        continue
                    token = re.sub(r"[^\w']", "", str(word.get("word") or ""), flags=re.UNICODE)
                    if not token or token.isspace():
                        continue
                    try:
                        first_offset = int(word["start_sample"])
                        last_offset = int(word["end_sample"])
                    except (KeyError, TypeError, ValueError):
                        continue
                    first = max(0, min(right - left, first_offset))
                    last = max(first, min(right - left, last_offset))
                    absolute_first = left + first
                    absolute_last = left + last
                    if absolute_last > absolute_first:
                        group_words.append({"word": token, "start": round(absolute_first / rate, 3),
                                            "end": round(absolute_last / rate, 3)})
            if group_words:
                words.extend(group_words)
            else:
                # 对齐语言不支持或对齐失败时，按发言起止时间保留词级行，分句字幕仍用模型给出的精确时间。
                for segment in turns:
                    words.append({"word": segment["text"], "start": segment["start"], "end": segment["end"]})
        return words

    def close(self) -> None:
        if not getattr(self, "_closed", True):
            self._closed = True
            self._finalizer()

    def is_alive(self) -> bool:
        return not getattr(self, "_closed", False) and self._proc.poll() is None


def _join_alignment_text(turns: list[dict[str, Any]]) -> str:
    text = ""
    for turn in turns:
        piece = turn["text"]
        if not text or text[-1].isspace() or piece[:1].isspace():
            text += piece
        elif "\u3400" <= text[-1] <= "\u9fff" and "\u3400" <= piece[0] <= "\u9fff":
            text += piece
        else:
            text += " " + piece
    return text.strip()


def _align_language(text: str) -> str:
    # Qwen3 Forced Aligner 支持 zh/yue/en/ja/ko/fr/de/it/pt/ru/es；其他文字按整句给时间。
    if re.search(r"[\u3040-\u30ff]", text):
        return "Japanese"
    if re.search(r"[\uac00-\ud7af]", text):
        return "Korean"
    if re.search(r"[\u3400-\u9fff]", text):
        return "Chinese"
    if re.search(r"[\u0400-\u04ff]", text):
        return "Russian"
    if re.search(r"[\u0600-\u06ff\u0900-\u0dff\u10a0-\u10ff\u1200-\u137f\uac00-\ud7ff]", text):
        # 阿拉伯、天城文、格鲁吉亚、埃塞俄比亚等文字不在 11 种支持列表内。
        return ""
    # 拉丁字母文本（含法语/德语/西语/意语/葡语重音字符）交由对齐器语言无关的拉丁分词处理；
    # 非支持文字已在上方排除。
    if re.search(r"[A-Za-z\u00c0-\u024f]", text):
        return "English"
    return ""
