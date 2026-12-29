"""MOSS-Transcribe-Diarize 的 Python 侧清单、分发、协议、准入、接口、合并与字幕契约测试。"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

import httpx
import numpy as np
import pytest
import soundfile as sf
from fastapi import HTTPException
from fastapi.testclient import TestClient

from vvoice import admission, catalog as catalog_module, main, modelhub, runtime
from vvoice.audiocpp import AudioCppRecognizer, _align_language
from vvoice.creative import models as creative_models
from vvoice.full_transcription import DecodedAudio, SpeechPart, split_parts, segment_policy
from vvoice.transcript import merge_segment_transcripts, normalize_transcript, subtitle

MOSS_KEY = "audiocpp-moss-transcribe-diarize-q8"
MOSS_MODEL_REL = "MOSS-Transcribe-Diarize-GGUF/moss-transcribe-diarize-q8_0.gguf"
ALIGNER_REL = "Qwen3-ForcedAligner-0.6B-GGUF/qwen3-forced-aligner-0.6b-q8_0.gguf"
MOSS_SHA = "93eea5865615e270b827752945f2dfd0f522ed673f4f551675e9013170173679"
ALIGNER_SHA = "bf4fec616f77a20d89a649cd1c97bda269644eeb3cf906d1f7488a52d71f7cb2"
MOSS_SIZE = 1132110560
ALIGNER_SIZE = 1129969856


# ---------------------------------------------------------------------------
# 1. 模型清单与依赖分发
# ---------------------------------------------------------------------------

def test_moss_descriptor_in_speech_catalog_and_management():
    speech = {row["key"]: row for row in catalog_module.catalog()}
    managed = {row["key"]: row for row in modelhub.management_catalog()}
    assert MOSS_KEY in speech and speech[MOSS_KEY]["kind"] == "asr"
    assert MOSS_KEY in managed
    item = speech[MOSS_KEY]
    assert item["runtime"]["factory"] == "audio_cpp"
    assert item["runtime"]["family"] == "moss_transcribe_diarize"
    assert item["family"] == "moss_transcribe_diarize"
    assert item["runtime"]["model_id"] == "moss-transcribe-diarize-q8"
    assert item["translation"] is False
    assert item["streaming"] is False
    assert item["timestamps"]["word"] is True
    assert item["dependencies"] == ["qwen3-forced-aligner-0.6b-q8"]
    assert len(item["shared_files"]) == 2
    assert sum(f["size"] for f in item["shared_files"]) == MOSS_SIZE + ALIGNER_SIZE
    assert round(sum(f["size"] for f in item["shared_files"]) / 1e9, 2) == 2.26
    digests = {f["path"]: (f["size"], f["sha256"]) for f in item["shared_files"]}
    assert digests == {MOSS_MODEL_REL: (MOSS_SIZE, MOSS_SHA), ALIGNER_REL: (ALIGNER_SIZE, ALIGNER_SHA)}
    # 其他上游 ASR（如 qwen3-asr）不能被加入同步 speech 目录。
    assert "audiocpp-qwen3-asr-0.6b-q8" not in speech
    # 所有文件级 revision/repo 分发路径与 Python 共享路径一致。
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "publisher_check", Path(__file__).resolve().parents[1] / "scripts/publish_creative_models.py"
    )
    pub = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pub)
    pub_map = {f["path"]: f for f in pub.file_specs()}
    for row in creative_models(include_non_speech=True):
        for file in row["shared_files"]:
            assert file["path"] in pub_map, (row["key"], file["path"])
            assert pub_map[file["path"]]["sha256"] == file["sha256"]
    moss_pub = pub_map[MOSS_MODEL_REL]
    assert moss_pub["revision"] == "6cfb9fb92f11caa4c99665eff95f9ed44daad818"
    assert pub_map[ALIGNER_REL]["revision"] == pub.REVISION


def test_moss_files_ready_requires_both_weights_and_matching_sha(monkeypatch, tmp_path):
    root = tmp_path / "export" / "ms" / "vivibit" / "v-voice-audiocpp-gguf" / "current"
    for rel, content in [(MOSS_MODEL_REL, b"moss"), (ALIGNER_REL, b"align")]:
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    item = {
        "key": MOSS_KEY, "modelscope_repo": "vivibit/v-voice-audiocpp-gguf",
        "runtime": {"files": {"file_0": MOSS_MODEL_REL, "file_1": ALIGNER_REL}},
        "shared_files": [
            {"path": MOSS_MODEL_REL, "size": 4, "sha256": hashlib.sha256(b"moss").hexdigest()},
            {"path": ALIGNER_REL, "size": 5, "sha256": hashlib.sha256(b"align").hexdigest()},
        ],
    }
    monkeypatch.setattr(catalog_module, "settings", SimpleNamespace(modelhub_root=tmp_path, data_dir=tmp_path / "data"))
    assert catalog_module.model_files_ready(item) == (True, "")
    (root / ALIGNER_REL).write_bytes(b"broken")
    ready, reason = catalog_module.model_files_ready(item)
    assert ready is False and reason
    # 回退路径：若曾按 mirrors/<repo>/... 存放对齐器，也能识别。
    (root / ALIGNER_REL).unlink()
    alt = root / "mirrors" / "audio-cpp" / "audio.cpp-gguf" / ALIGNER_REL
    alt.parent.mkdir(parents=True, exist_ok=True)
    alt.write_bytes(b"align")
    item["runtime"]["alternate_files"] = {"file_1": [f"mirrors/audio-cpp/audio.cpp-gguf/{ALIGNER_REL}"]}
    assert catalog_module.model_files_ready(item) == (True, "")
    files = catalog_module.resolve_files(item)
    assert files["file_0"].endswith("moss-transcribe-diarize-q8_0.gguf")
    assert files["file_1"].endswith("qwen3-forced-aligner-0.6b-q8_0.gguf")


def test_registry_passes_main_and_aligner_paths_to_recognizer(monkeypatch, tmp_path):
    main_w = tmp_path / "moss.gguf"
    align_w = tmp_path / "aligner.gguf"
    main_w.write_bytes(b"m")
    align_w.write_bytes(b"a")
    item = {
        "key": MOSS_KEY, "kind": "asr", "family": "moss_transcribe_diarize",
        "modelscope_repo": "vivibit/v-voice-audiocpp-gguf",
        "runtime": {
            "family": "audio_cpp", "factory": "audio_cpp",
            "files": {"file_0": MOSS_MODEL_REL, "file_1": ALIGNER_REL},
        },
    }
    captured = {}

    class FakeRecognizer:
        def __init__(self, model_path, family, provider, num_threads, *, aligner_path=None):
            captured.update(model=model_path, family=family, provider=provider, aligner=aligner_path)

        def close(self):
            pass

    monkeypatch.setattr(runtime, "find_model", lambda *_: item)
    monkeypatch.setattr(catalog_module, "model_files_ready", lambda _: (True, ""))
    monkeypatch.setattr(runtime, "resolve_files", lambda _: {"file_0": str(main_w), "file_1": str(align_w)})
    monkeypatch.setattr("vvoice.audiocpp.AudioCppRecognizer", FakeRecognizer)
    reg = runtime.RuntimeRegistry()
    reg.asr(MOSS_KEY)
    assert captured["model"] == str(main_w)
    assert captured["aligner"] == str(align_w)
    reg.unload()

    monkeypatch.setattr(catalog_module, "model_files_ready", lambda _: (False, "checksum mismatch"))
    with pytest.raises(FileNotFoundError, match="Verify or download"):
        reg.asr(MOSS_KEY)


# ---------------------------------------------------------------------------
# 2. audio.cpp 调用协议与时间对齐
# ---------------------------------------------------------------------------

def test_moss_diarize_protocol_alignment_and_fallback(monkeypatch, tmp_path):
    requests = []
    align_responses = [
        # 第一组：对齐器正常返回（中文）
        {"words": [
            {"word": "你好", "start_sample": 1600, "end_sample": 4800},
            {"word": "，", "start_sample": 4800, "end_sample": 5000},
            {"word": "世界", "start_sample": 5600, "end_sample": 8000},
        ]},
        # 第二组：模拟不支持语言/纯表情文字，走分句时间回退
    ]
    mode = {"align_mode": "normal"}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')

        def do_POST(self):
            length = int(self.headers["Content-Length"])
            body = json.loads(self.rfile.read(length))
            assert Path(body["request"]["audio"]).is_file()
            requests.append(body)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            if body["model"] != "index" and mode["align_mode"] == "fail":
                self.wfile.write(json.dumps({"detail": "unsupported script"}).encode("utf-8"))
                return
            if body["model"] == "index":
                out = {
                    "text": "[1.00][S01]你好世界[3.00][35.00][S02]second turn[38.00]",
                    "language": "zh",
                    "speaker_turns": [
                        {"speaker_id": "S02", "text": "second turn", "start_sample": 560_000, "end_sample": 608_000},
                        {"speaker_id": "S01", "text": "你好世界", "start_sample": 16_000, "end_sample": 48_000},
                        {"speaker_id": "S01", "text": "  ", "start_sample": 1, "end_sample": 2},
                    ],
                }
            else:
                out = align_responses.pop(0) if align_responses else {"words": []}
            self.wfile.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    class FakeProc:
        returncode = None
        stderr = None

        def poll(self):
            return self.returncode

        def terminate(self):
            self.returncode = 0

        def wait(self, timeout=None):
            return 0

        def kill(self):
            self.returncode = -9

    fake_bin = tmp_path / "audiocpp_server"
    fake_bin.write_text("#!/bin/sh\n")
    fake_proc = FakeProc()
    monkeypatch.setattr("vvoice.audiocpp._free_port", lambda: server.server_address[1])
    monkeypatch.setattr("vvoice.audiocpp.subprocess.Popen", lambda *a, **k: fake_proc)

    try:
        rec = AudioCppRecognizer(
            "/models/moss.gguf", "moss_transcribe_diarize", "cuda", 4,
            server_bin=str(fake_bin), aligner_path="/models/align.gguf",
        )
        config = json.loads((Path(rec._tmp_dir.name) / "server.json").read_text(encoding="utf-8"))
        assert config["max_loaded_models"] == 2 and config["lazy_load"] is True
        assert config["models"][0]["family"] == "moss_transcribe_diarize"
        assert config["models"][1]["id"] == "align" and config["models"][1]["task"] == "align"
        samples = np.zeros(45 * 16000, dtype=np.float32)
        out = rec.transcribe(samples, 16000)
        assert [s["speaker"] for s in out["segments"]] == ["S01", "S02"]
        assert out["segments"][0]["start"] == pytest.approx(1.0)
        assert out["segments"][0]["end"] == pytest.approx(3.0)
        assert out["segments"][1]["start"] == pytest.approx(35.0)
        assert out["text"] == "你好世界\nsecond turn"
        index_req = requests[0]["request"]
        assert int(index_req["options"]["max_tokens"]) == 5120
        align_req = requests[1]["request"]
        assert align_req["language"] == "Chinese"
        assert align_req["options"]["clamp_timestamps_to_audio"] == "true"
        assert len(out["words"]) == 3
        assert out["words"][0]["start"] == pytest.approx((max(0, 16000 - 3200) + 1600) / 16000)
        assert out["words"][2] == {"word": "second turn", "start": 35.0, "end": 38.0}

        # 对齐失败（非内存类错误）时保留分句时间回退词，识别结果不丢。
        mode["align_mode"] = "fail"
        fallback = rec._diarize(samples, 16000)
        assert len(fallback["words"]) == 2
        assert fallback["words"][0]["start"] == fallback["segments"][0]["start"]
        rec.close()
        assert fake_proc.terminate is not None
    finally:
        server.shutdown()
        server.server_close()


def test_moss_diarize_error_handling_and_alignment_language(monkeypatch):
    assert _align_language("こんにちは") == "Japanese"
    assert _align_language("안녕하세요") == "Korean"
    assert _align_language("Привет") == "Russian"
    assert _align_language("中文和 English") == "Chinese"
    assert _align_language("مرحبا") == ""
    rec = AudioCppRecognizer.__new__(AudioCppRecognizer)
    # MOSS 返回文字但 speaker_turns 为空时不能伪装成有说话人的成功
    monkeypatch.setattr(rec, "_run", lambda *_a, **_k: {"text": "orphan", "speaker_turns": []})
    with pytest.raises(RuntimeError, match="without speaker turns"):
        rec._diarize(np.zeros(16000, dtype=np.float32), 16000)
    # 空音频上的完全空响应合法
    monkeypatch.setattr(rec, "_run", lambda *_a, **_k: {"text": "", "speaker_turns": []})
    assert rec._diarize(np.zeros(16000, dtype=np.float32), 16000)["segments"] == []
    with pytest.raises(ValueError, match="16 kHz"):
        rec._diarize(np.zeros(16000, dtype=np.float32), 24000)


def test_moss_text_normalization_keeps_speaker_segments():
    parsed = normalize_transcript({
        "text": "你好\n你好",
        "segments": [
            {"id": 0, "speaker": "S01", "start": 0.1, "end": 1.2, "text": "你好"},
            {"id": 1, "speaker": "S02", "start": 1.5, "end": 2.0, "text": "世界"},
        ],
        "words": [{"word": "你", "start": 0.1, "end": 0.2}],
    }, 2.5)
    assert parsed["text"] == "你好\n世界"
    assert len(parsed["segments"]) == 2
    assert parsed["words"][0]["word"] == "你"
    assert parsed["duration"] == 2.5


# ---------------------------------------------------------------------------
# 3. VOS 调度准入与输入限制
# ---------------------------------------------------------------------------

@pytest.fixture
def moss_binding(monkeypatch):
    limits = {"duration_seconds": 3600, "sample_rate": 48000, "hotwords_characters": 0, "input_bytes": MOSS_MAX_BYTES}
    config = {
        "url": "http://scheduler.invalid/api/v1", "token": "x" * 32,
        "upstream_url": "http://voice.invalid/v1", "input_limits_version": 1,
        "models": {MOSS_KEY: "moss.infer", "sensevoice-int8": "sv.infer"},
        "model_limits": {MOSS_KEY: limits},
    }
    monkeypatch.setenv("VVOICE_SCHEDULER_REQUIRED", "true")
    monkeypatch.setattr(admission, "configuration", lambda: config)
    return config, limits


MOSS_MAX_BYTES = 3600 * 32000 + 44


def test_moss_requires_scheduler_approval_and_uses_tightened_limits(moss_binding):
    config, limits = moss_binding
    got = admission.model_limits(MOSS_KEY)
    assert got == limits
    # 收紧调度器上限，不放宽
    config["model_limits"][MOSS_KEY].update(duration_seconds=120, sample_rate=16000, input_bytes=120 * 32000 + 44)
    got = admission.model_limits(MOSS_KEY)
    assert got["duration_seconds"] == 120 and got["input_bytes"] == 120 * 32000 + 44
    assert got["sample_rate"] == 16000
    # 移除模型批准 -> 503
    config["models"].pop(MOSS_KEY)
    with pytest.raises(HTTPException) as err:
        admission.model_limits(MOSS_KEY)
    assert err.value.status_code == 503
    # 非整数校准值 -> 503（不抛未捕获的 TypeError）
    config["models"][MOSS_KEY] = "moss.infer"
    config["model_limits"][MOSS_KEY]["duration_seconds"] = "3600"
    with pytest.raises(HTTPException) as err:
        admission.model_limits(MOSS_KEY)
    assert err.value.status_code == 503


def test_moss_non_scheduled_local_ceiling(monkeypatch):
    monkeypatch.delenv("VVOICE_SCHEDULER_REQUIRED", raising=False)
    limits = admission.model_limits(MOSS_KEY)
    assert limits["duration_seconds"] == 3600 and limits["sample_rate"] == 48000
    admission.validate_inputs(MOSS_KEY, duration_seconds=3600, sample_rate=16000, hotwords_characters=0)
    with pytest.raises(HTTPException) as err:
        admission.validate_inputs(MOSS_KEY, duration_seconds=3600.1)
    assert err.value.status_code == 422


def test_moss_legacy_unbounded_does_not_bypass_single_pass_limits(moss_binding):
    config, limits = moss_binding
    config["model_limits"] = {"sensevoice-int8": {
        "duration_seconds": 20, "sample_rate": 24000, "hotwords_characters": 0, "input_bytes": 1048576,
    }}
    config.update(mixed_input_limits_version=1, legacy_unbounded_models=[MOSS_KEY])
    config["models"]["sensevoice-int8"] = "sv.infer"
    got = admission.model_limits(MOSS_KEY)
    assert got == {"duration_seconds": 3600, "input_bytes": MOSS_MAX_BYTES, "sample_rate": 48000, "hotwords_characters": 0}
    # 裸模型 ID 不能借用调度审批
    config["legacy_unbounded_models"].remove(MOSS_KEY)
    config["model_limits"][MOSS_KEY] = dict(limits)
    with pytest.raises(HTTPException) as err:
        admission.model_limits("moss-transcribe-diarize-q8")
    assert err.value.status_code == 503


def test_moss_calibrated_input_limits_reject_oversize_before_permit(moss_binding, monkeypatch):
    config, limits = moss_binding
    config["model_limits"][MOSS_KEY].update(duration_seconds=10, input_bytes=10 * 32000 + 44)
    monkeypatch.setattr(admission, "controller", lambda *a, **k: pytest.fail("must not take permit for oversized audio"))
    monkeypatch.setattr(main, "admit_model", admission.admit_model)
    wav = io.BytesIO()
    sf.write(wav, np.zeros(11 * 16000, dtype=np.float32), 16000, format="WAV", subtype="PCM_16")
    client = TestClient(admission.AdmissionMiddleware(main.app))
    response = client.post(
        "/v1/audio/transcriptions",
        data={"model": MOSS_KEY},
        files={"file": ("11s.wav", wav.getvalue(), "audio/wav")},
    )
    assert response.status_code == 413, response.text
    # 编码体积很小但解码时长超限（FLAC 压缩 11 秒静音）：422 且不取许可
    flac = io.BytesIO()
    sf.write(flac, np.zeros(11 * 16000, dtype=np.float32), 16000, format="FLAC")
    assert len(flac.getvalue()) < 320044
    response = client.post(
        "/v1/audio/transcriptions",
        data={"model": MOSS_KEY},
        files={"file": ("11s.flac", flac.getvalue(), "audio/flac")},
    )
    assert response.status_code == 422, response.text


# ---------------------------------------------------------------------------
# 4. 常规接口与声纹参数冲突
# ---------------------------------------------------------------------------

@pytest.fixture
def moss_api(monkeypatch):
    monkeypatch.delenv("VVOICE_SCHEDULER_REQUIRED", raising=False)
    item = next(m for m in creative_models(include_non_speech=True) if m["family"] == "moss_transcribe_diarize")
    monkeypatch.setattr(main, "find_model", lambda key, kind=None: item if key == MOSS_KEY else (_ for _ in ()).throw(KeyError(key)))
    monkeypatch.setattr("vvoice.catalog.model_files_ready", lambda _: (True, ""))
    async def admit(_key):
        return None
    monkeypatch.setattr(main, "admit_model", admit)
    monkeypatch.setattr(main, "decode_audio", lambda data, name, **_kw: (np.zeros(2 * 16000, dtype=np.float32), 16000))
    return TestClient(main.app), item


def test_moss_speaker_model_conflict_returns_422_on_transcriptions_and_full(moss_api, monkeypatch):
    client, item = moss_api
    monkeypatch.setattr(main, "model_limits", lambda _m: None)
    resp = client.post(
        "/v1/audio/transcriptions",
        data={"model": MOSS_KEY, "speaker_model": "speaker-campplus-zh-en", "response_format": "verbose_json"},
        files={"file": ("a.wav", b"wav-bytes", "audio/wav")},
    )
    assert resp.status_code == 422
    assert "speaker_model" in resp.json()["detail"]

    resp_full = client.post(
        "/v1/audio/transcriptions/full",
        data={"model": MOSS_KEY, "speaker_model": "speaker-campplus-zh-en"},
        files={"file": ("a.wav", b"wav-bytes", "audio/wav")},
    )
    assert resp_full.status_code == 422
    assert resp_full.json()["complete"] is False
    assert resp_full.headers["x-vvoice-transcription-complete"] == "false"


def test_moss_translation_unsupported_and_response_formats(moss_api, monkeypatch):
    client, _ = moss_api
    monkeypatch.setattr(main, "model_limits", lambda _m: None)
    tr = client.post(
        "/v1/audio/translations",
        data={"model": MOSS_KEY},
        files={"file": ("a.wav", b"wav", "audio/wav")},
    )
    assert tr.status_code == 422

    fake_result = {
        "text": "你好\nhello & <world>",
        "language": "zh",
        "duration": 2.0,
        "words": [],
        "segments": [
            {"id": 0, "speaker": "S01", "text": "你好", "start": 0.0, "end": 0.9},
            {"id": 1, "speaker": "S02", "text": "hello & <world>", "start": 1.0, "end": 2.0},
        ],
    }
    monkeypatch.setattr(main, "transcribe", lambda *a, **k: fake_result)

    j = client.post("/v1/audio/transcriptions", data={"model": MOSS_KEY, "response_format": "json"}, files={"file": ("a.wav", b"x")})
    assert j.status_code == 200 and j.json() == {"text": fake_result["text"]}

    t = client.post("/v1/audio/transcriptions", data={"model": MOSS_KEY, "response_format": "text"}, files={"file": ("a.wav", b"x")})
    assert t.status_code == 200 and t.text == fake_result["text"]

    vj = client.post("/v1/audio/transcriptions", data={"model": MOSS_KEY, "response_format": "verbose_json"}, files={"file": ("a.wav", b"x")})
    assert vj.status_code == 200
    assert vj.json()["segments"][0]["speaker"] == "S01"
    assert "speaker" not in vj.json(), "MOSS 不应生成声纹匹配块"

    srt = client.post("/v1/audio/transcriptions", data={"model": MOSS_KEY, "response_format": "srt"}, files={"file": ("a.wav", b"x")})
    assert srt.status_code == 200 and "text/plain" in srt.headers["content-type"]
    assert "S01: 你好" in srt.text and "S02: hello & <world>" in srt.text

    vtt = client.post("/v1/audio/transcriptions", data={"model": MOSS_KEY, "response_format": "vtt"}, files={"file": ("a.wav", b"x")})
    assert vtt.status_code == 200 and "text/vtt" in vtt.headers["content-type"]
    assert vtt.text.startswith("WEBVTT")
    assert "<v S01>你好" in vtt.text
    assert "&amp;" in vtt.text and "&lt;world&gt;" in vtt.text


def test_moss_unready_and_oom_reasons(moss_api, monkeypatch):
    client, _ = moss_api
    monkeypatch.setattr(main, "model_limits", lambda _m: None)
    monkeypatch.setattr(main, "transcribe", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("MOSS model or aligner unavailable")))
    r = client.post("/v1/audio/transcriptions", data={"model": MOSS_KEY}, files={"file": ("a.wav", b"x")})
    assert r.status_code == 409 and "aligner" in r.json()["detail"]

    monkeypatch.setattr(main, "transcribe", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Insufficient memory for inference. Unload other models and retry.")))
    r = client.post("/v1/audio/transcriptions", data={"model": MOSS_KEY}, files={"file": ("a.wav", b"x")})
    assert r.status_code == 500 and "Insufficient memory" in r.json()["detail"]


# ---------------------------------------------------------------------------
# 5. 分段编号互斥、时间偏移与部分失败
# ---------------------------------------------------------------------------

def test_speaker_labels_do_not_collide_across_parts():
    part1 = {
        "text": "你好\n世界", "words": [], "tokens": [], "timestamps": [], "duration": 10.0,
        "segments": [
            {"id": 0, "speaker": "S01", "text": "你好", "start": 0.1, "end": 2.0},
            {"id": 1, "speaker": "S02", "text": "世界", "start": 3.0, "end": 5.0},
        ],
    }
    part2 = {
        "text": "再见", "words": [], "tokens": [], "timestamps": [], "duration": 8.0,
        "segments": [{"id": 0, "speaker": "S01", "text": "再见", "start": 0.5, "end": 4.0}],
    }
    merged = merge_segment_transcripts([part1, part2], [0.0, 10.0], 18.0)
    assert [s["speaker"] for s in merged["segments"]] == ["S01", "S02", "S03"]
    assert merged["segments"][2]["start"] == pytest.approx(10.5)
    assert merged["segments"][2]["end"] == pytest.approx(14.0)
    assert [s["id"] for s in merged["segments"]] == [0, 1, 2]
    assert merged["text"] == "你好\n世界\n再见"
    # 单段偏移也生效且不修改原 dict
    single = merge_segment_transcripts([part2], [20.0], 28.0)
    assert single["segments"][0]["start"] == pytest.approx(20.5)
    assert part2["segments"][0]["start"] == 0.5


def test_moss_full_uses_diarize_split_and_keeps_speakers(moss_api, monkeypatch):
    client, _ = moss_api
    monkeypatch.setattr(main, "model_limits", lambda _m: {
        "duration_seconds": 10, "sample_rate": 48000, "hotwords_characters": 0, "input_bytes": 10 * 32000 + 44,
    })
    audio_dec = DecodedAudio(
        samples=np.zeros(25 * 16000, dtype=np.float32), duration=25.0,
        source_sample_rate=48000, source_channels=2, source_sha256="b" * 64,
    )

    async def fake_decode(*_args):
        return audio_dec

    monkeypatch.setattr(main, "decode_upload", fake_decode)
    seen_kwargs = []

    def fake_split(samples, policy, *, diarize=False):
        seen_kwargs.append(diarize)
        assert diarize is True
        assert policy.max_seconds == 10.0
        # 25 秒切成 10s(0-10)、10s(10-20)、5s(20-25)
        return [
            SpeechPart(0, 0.0, samples[:10 * 16000]),
            SpeechPart(1, 10.0, samples[10 * 16000:20 * 16000]),
            SpeechPart(2, 20.0, samples[20 * 16000:]),
        ]

    monkeypatch.setattr(main, "split_parts", fake_split)
    counter = {"i": 0}

    def fake_transcribe(key, samples, rate, language, task, *rest):
        i = counter["i"]
        counter["i"] += 1
        assert key == MOSS_KEY and task == "transcribe"
        return {
            "text": f"part{i} 内容", "segments": [{"id": 0, "speaker": "S01", "text": f"part{i} 内容", "start": 0.1, "end": 1.5}],
            "words": [{"word": f"part{i}", "start": 0.1, "end": 1.0}],
        }

    monkeypatch.setattr(main, "transcribe", fake_transcribe)
    r = client.post(
        "/v1/audio/transcriptions/full",
        data={"model": MOSS_KEY, "response_format": "verbose_json"},
        files={"file": ("long.wav", b"data", "audio/wav")},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["complete"] is True and body["parts_total"] == 3
    assert [s["speaker"] for s in body["segments"]] == ["S01", "S02", "S03"]
    assert [s["start"] for s in body["segments"]] == [0.1, 10.1, 20.1]
    assert body["segments"][2]["end"] == 21.5

    r_srt = client.post(
        "/v1/audio/transcriptions/full",
        data={"model": MOSS_KEY, "response_format": "srt"},
        files={"file": ("long.wav", b"data", "audio/wav")},
    )
    assert r_srt.status_code == 200
    assert "00:00:10,100 --> 00:00:11,500\nS02:" in r_srt.text


def test_moss_full_midway_failure_is_partial_and_never_complete(moss_api, monkeypatch):
    client, _ = moss_api
    monkeypatch.setattr(main, "model_limits", lambda _m: {
        "duration_seconds": 10, "sample_rate": 48000, "hotwords_characters": 0, "input_bytes": 10 * 32000 + 44,
    })
    audio_dec = DecodedAudio(
        samples=np.zeros(30 * 16000, dtype=np.float32), duration=30.0,
        source_sample_rate=16000, source_channels=1, source_sha256="c" * 64,
    )

    async def fake_decode(*_args):
        return audio_dec

    monkeypatch.setattr(main, "decode_upload", fake_decode)
    parts = [SpeechPart(0, 0.0, audio_dec.samples[:10 * 16000]), SpeechPart(1, 10.0, audio_dec.samples[10 * 16000:20 * 16000]),
             SpeechPart(2, 20.0, audio_dec.samples[20 * 16000:])]
    monkeypatch.setattr(main, "split_parts", lambda *_a, **_k: parts)
    calls = []

    def fake_transcribe(*args):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("Insufficient memory for inference. Unload other models and retry.")
        return {"text": "首段", "segments": [{"id": 0, "speaker": "S01", "text": "首段", "start": 0.0, "end": 2.0}]}

    monkeypatch.setattr(main, "transcribe", fake_transcribe)
    for fmt in ("json", "verbose_json", "srt", "vtt", "text"):
        calls.clear()
        r = client.post(
            "/v1/audio/transcriptions/full",
            data={"model": MOSS_KEY, "response_format": fmt},
            files={"file": ("p.wav", b"data")},
        )
        assert r.status_code == 500
        assert r.headers["x-vvoice-transcription-complete"] == "false"
        body = r.json()
        assert body["complete"] is False
        assert body["error"]["code"] == "transcription_failed"
        assert body["error"]["part_number"] == 2
        assert body["partial"]["complete"] is False
        assert body["partial"]["text"] == "首段"
        assert body["partial"]["parts_completed"] == 1 and body["partial"]["parts_total"] == 3


def test_moss_full_gateway_permit_and_calibration_guards(moss_api, monkeypatch):
    client, _ = moss_api
    monkeypatch.setattr(main, "model_limits", lambda _m: {
        "duration_seconds": 10, "sample_rate": 48000, "hotwords_characters": 0, "input_bytes": 10 * 32000 + 44,
    })
    r = client.post(
        "/v1/audio/transcriptions/full",
        data={"model": MOSS_KEY},
        files={"file": ("a.wav", b"data")},
        headers={"X-VScheduler-Permit-ID": "p1", "X-VScheduler-Execution-Token": "t" * 32, "X-VScheduler-Executor-ID": "e"},
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "direct_admission_required"
    assert r.json()["complete"] is False


def test_split_parts_diarize_keeps_context_and_respects_cap(monkeypatch):
    # 分人模式保留多轮上下文，不按短 VAD 句切分；只在达到模型单段上限时低能量切分。
    policy = segment_policy({"duration_seconds": 10, "input_bytes": 10 * 32000 + 44, "sample_rate": 16000})
    monkeypatch.setattr("vvoice.full_transcription.vad_available", lambda: True)
    monkeypatch.setattr("vvoice.full_transcription._speech_segments", lambda *a, **k: pytest.fail("diarize should not split on short VAD turns"))
    samples = np.ones(25 * 16000, dtype=np.float32) * 0.5
    # 9.5s–9.6s、19.2s–19.3s 处制造低能量间隔，供 _quiet_cut 选择切点
    samples[int(9.5 * 16000):int(9.6 * 16000)] = 0.0
    samples[int(19.0 * 16000):int(19.1 * 16000)] = 0.0
    parts = split_parts(samples, policy, diarize=True)
    assert len(parts) == 3
    assert parts[0].start == 0.0
    for prev, cur in zip(parts, parts[1:]):
        assert cur.start == pytest.approx(prev.end, abs=1e-6)
        assert 8.0 <= cur.start - prev.start <= policy.max_seconds
    assert sum(len(p.samples) for p in parts) == len(samples)
    assert all(p.wav_bytes <= policy.max_wav_bytes for p in parts)

    # 长时音频 max_tokens 预算超过默认 5120 时随之放大
    rec = AudioCppRecognizer.__new__(AudioCppRecognizer)
    captured = []
    monkeypatch.setattr(rec, "_run", lambda s, r, m, req: (captured.append(req) or {"text": "", "speaker_turns": []}))
    rec._diarize(np.zeros(600 * 16000, dtype=np.float32), 16000)
    assert int(captured[0]["options"]["max_tokens"]) == 600 * 10 + 512


# ---------------------------------------------------------------------------
# 6. SRT / VTT 转义与模型管理 dismiss 闭环
# ---------------------------------------------------------------------------

def test_subtitle_escapes_special_chars_and_blocks():
    result = {
        "duration": 5.0,
        "segments": [
            {"id": 0, "speaker": "  张 三  ", "start": 0.0, "end": 1.25, "text": "第一行\r\n\r\n第二行 <b>&\"</b>\x00"},
            {"id": 1, "speaker": "", "start": 2.0, "end": 3.5, "text": "未分配行"},
        ],
    }
    srt = subtitle(result, "srt")
    assert "张 三: 第一行\n第二行 <b>&\"</b>" in srt
    assert "\n\n" not in srt.split("\n", 3)[2] or "第二行" in srt
    # 每个 cue 必须恰好以单个空行分隔
    blocks = [b for b in srt.strip().split("\n\n")]
    assert len(blocks) == 2
    assert "未分配行" in blocks[1] and ": 未分配" not in blocks[1]

    vtt = subtitle(result, "vtt")
    assert vtt.startswith("WEBVTT\n\n")
    assert "<v 张 三>第一行\n第二行 &lt;b&gt;&amp;\"&lt;/b&gt;" in vtt
    assert "\x00" not in vtt and "\r" not in vtt
    # 名字里的尖括号与 & 也转义
    vtt2 = subtitle({"segments": [{"start": 0, "end": 1, "speaker": "A<B&", "text": "<tag>"}]}, "vtt")
    assert "<v A&lt;B&amp;>&lt;tag&gt;" in vtt2
    with pytest.raises(ValueError):
        subtitle(result, "ass")


def test_dismiss_removes_failed_task_banner_end_to_end(monkeypatch, tmp_path):
    item = {
        "key": MOSS_KEY, "name": "MOSS Q8", "kind": "asr", "backend": "audio.cpp",
        "modelscope_repo": "vivibit/v-voice-audiocpp-gguf",
        "shared_files": [{"path": MOSS_MODEL_REL, "size": 4, "sha256": hashlib.sha256(b"good").hexdigest()}],
    }
    # 本地未安装权重，初始有失败任务
    (tmp_path / "other").mkdir()
    state = {
        "tasks": [{"task_id": "failed-moss", "model_id": "ms://vivibit/v-voice-audiocpp-gguf",
                   "phase": "FAILED", "files": [MOSS_MODEL_REL], "progress": 0.5, "error_msg": "HTTP_404"}],
        "models": [{"model_id": "ms://vivibit/v-voice-audiocpp-gguf", "status": "failed", "error_msg": "HTTP_404"}],
        "deleted": [],
    }

    async def lists(client):
        return state["models"], list(state["tasks"])

    def handler(request):
        if request.method == "DELETE":
            tid = request.url.path.rsplit("/", 1)[-1]
            state["tasks"] = [t for t in state["tasks"] if t["task_id"] != tid]
            state["deleted"].append(tid)
            return httpx.Response(200, json={"deleted": True})
        return httpx.Response(200, json=[])

    client_class = httpx.AsyncClient
    monkeypatch.setattr(modelhub, "_modelhub_lists", lists)
    monkeypatch.setattr(modelhub, "management_catalog", lambda: [item])
    monkeypatch.setattr(modelhub, "model_root", lambda _: tmp_path)
    monkeypatch.setattr(modelhub, "states", modelhub.states)
    monkeypatch.setattr(modelhub, "_shared_status", lambda _: (False, "shared model files are incomplete"))
    monkeypatch.setattr(modelhub, "model_files_ready", lambda _: (False, "shared model files are incomplete"))
    monkeypatch.setattr(modelhub.httpx, "AsyncClient", lambda **kw: client_class(transport=httpx.MockTransport(handler)))

    rows = asyncio.run(modelhub.list_models([item]))
    assert rows[0]["status"] == "failed"
    assert rows[0]["task"]["id"] == "failed-moss"
    assert rows[0]["task"]["phase"] == "failed"
    assert rows[0]["error"] == "HTTP_404"

    res = asyncio.run(modelhub.dismiss_model_task(MOSS_KEY))
    assert res == {"status": "dismissed", "tasks": ["failed-moss"]}
    assert state["deleted"] == ["failed-moss"]

    rows_after = asyncio.run(modelhub.list_models([item]))
    assert rows_after[0]["task"] is None
    assert rows_after[0]["status"] == "not_installed"
    assert rows_after[0]["error"] == ""


# ---------------------------------------------------------------------------
# 7. 未就绪预检与推理子进程故障恢复
# ---------------------------------------------------------------------------

def test_moss_not_ready_checked_before_decode_and_permit(moss_api, monkeypatch):
    client, _ = moss_api
    monkeypatch.setattr(main, "model_limits", lambda _m: {
        "duration_seconds": 3600, "sample_rate": 48000, "hotwords_characters": 0, "input_bytes": MOSS_MAX_BYTES,
    })
    monkeypatch.setattr(main, "decode_audio", lambda *_a, **_k: (np.zeros(16000, dtype=np.float32), 16000))
    monkeypatch.setattr(main, "decode_calibrated_audio", lambda *_a, **_k: (np.zeros(16000, dtype=np.float32), 16000))
    monkeypatch.setattr("vvoice.catalog.model_files_ready", lambda _: (False, "Qwen3-ForcedAligner checksum mismatch"))
    monkeypatch.setattr(main, "decode_upload", lambda *_a, **_k: pytest.fail("must not decode full file when weights are not ready"))
    monkeypatch.setattr(main, "admit_model", lambda *_: pytest.fail("must not admit when weights are not ready"))

    r = client.post("/v1/audio/transcriptions", data={"model": MOSS_KEY}, files={"file": ("a.wav", b"data")})
    assert r.status_code == 409 and "Qwen3-ForcedAligner" in r.json()["detail"]

    rf = client.post("/v1/audio/transcriptions/full", data={"model": MOSS_KEY}, files={"file": ("a.wav", b"data")})
    assert rf.status_code == 409
    assert rf.json()["error"]["code"] == "model_not_ready"
    assert rf.json()["complete"] is False and "partial" not in rf.json()


def test_moss_dead_or_oom_server_is_evicted_and_recreated(monkeypatch, tmp_path):
    item = {
        "key": MOSS_KEY, "kind": "asr", "family": "moss_transcribe_diarize",
        "runtime": {"family": "moss_transcribe_diarize", "factory": "audio_cpp",
                    "files": {"file_0": MOSS_MODEL_REL, "file_1": ALIGNER_REL}},
    }
    created = []

    class DummyRec:
        def __init__(self, *args, **kwargs):
            self.alive = True
            self.closed = False
            created.append(self)

        def is_alive(self):
            return self.alive

        def close(self):
            self.closed = True
            self.alive = False

    monkeypatch.setattr(runtime, "find_model", lambda *_: item)
    monkeypatch.setattr("vvoice.catalog.model_files_ready", lambda _: (True, ""))
    monkeypatch.setattr(runtime, "resolve_files", lambda _: {"file_0": str(tmp_path / "m.gguf"), "file_1": str(tmp_path / "a.gguf")})
    monkeypatch.setattr("vvoice.audiocpp.AudioCppRecognizer", DummyRec)
    monkeypatch.setattr(runtime, "transcribe", runtime.transcribe)

    reg = runtime.RuntimeRegistry()
    r1 = reg.asr(MOSS_KEY)
    assert len(created) == 1
    r1.alive = False  # 子进程异常退出
    r2 = reg.asr(MOSS_KEY)
    assert r1.closed is True and len(created) == 2 and r2 is not r1

    # AudioCppRecognizer 在收到 OOM 响应时会自行 close 释放显存
    rec = AudioCppRecognizer.__new__(AudioCppRecognizer)
    rec._closed = False
    rec._proc = SimpleNamespace(poll=lambda: None)
    rec._tmp_dir = SimpleNamespace(name=str(tmp_path), cleanup=lambda: None)
    rec._base_url = "http://127.0.0.1:1"
    closed = []
    rec._finalizer = lambda: closed.append(True)
    import urllib.error
    err = urllib.error.HTTPError("http://x", 500, "Internal Error", hdrs=None, fp=io.BytesIO(b'{"error":"CUDA out of memory"}'))
    with monkeypatch.context() as m:
        m.setattr("urllib.request.urlopen", lambda *a, **k: (_ for _ in ()).throw(err))
        with pytest.raises(RuntimeError, match="Insufficient memory"):
            rec._run(np.zeros(1600, dtype=np.float32), 16000, "index", {"text": ""})
    assert rec._closed is True and closed == [True]


def test_moss_full_part_http_error_carries_part_number(moss_api, monkeypatch):
    client, _ = moss_api
    monkeypatch.setattr(main, "model_limits", lambda _m: {
        "duration_seconds": 10, "sample_rate": 48000, "hotwords_characters": 0, "input_bytes": 10 * 32000 + 44,
    })
    audio_dec = DecodedAudio(
        samples=np.zeros(20 * 16000, dtype=np.float32), duration=20.0,
        source_sample_rate=16000, source_channels=1, source_sha256="d" * 64,
    )

    async def fake_decode(*_args):
        return audio_dec

    monkeypatch.setattr(main, "decode_upload", fake_decode)
    monkeypatch.setattr(main, "split_parts", lambda *_a, **_k: [
        SpeechPart(0, 0.0, audio_dec.samples[:10 * 16000]),
        SpeechPart(1, 10.0, audio_dec.samples[10 * 16000:]),
    ])
    calls = []

    def fake_transcribe(*_args):
        calls.append(1)
        if len(calls) == 2:
            raise HTTPException(429, "Local compute resources are busy", headers={"Retry-After": "4"})
        return {"text": "第一段", "segments": [{"id": 0, "speaker": "S01", "text": "第一段", "start": 0.0, "end": 3.0}]}

    monkeypatch.setattr(main, "transcribe", fake_transcribe)
    r = client.post("/v1/audio/transcriptions/full", data={"model": MOSS_KEY}, files={"file": ("p.wav", b"d")})
    assert r.status_code == 429
    assert r.headers.get("retry-after") == "4"
    body = r.json()
    assert body["complete"] is False and body["error"]["code"] == "service_busy"
    assert body["error"]["part_number"] == 2 and body["error"]["parts_total"] == 2
    assert body["partial"]["text"] == "第一段" and body["partial"]["complete"] is False


def test_moss_bare_catalog_id_resolves_to_asr_descriptor(moss_api, monkeypatch):
    # moss_api 的 find_model mock 仅识别 MOSS_KEY；这里改回真实 find_model 验证别名解析。
    monkeypatch.setattr(main, "find_model", catalog_module.find_model)
    monkeypatch.setattr(main, "model_limits", lambda _m: None)
    monkeypatch.setattr("vvoice.catalog.model_files_ready", lambda _: (True, ""))
    client, _ = moss_api
    assert client.get(f"/api/v1/models/{MOSS_KEY}/input-limits").status_code == 200
    assert client.get("/api/v1/models/moss-transcribe-diarize-q8/input-limits").status_code == 200


def test_moss_scheduler_approved_bare_key_is_used_for_permit(monkeypatch):
    bare = "moss-transcribe-diarize-q8"
    limits = {"duration_seconds": 3600, "sample_rate": 16000, "hotwords_characters": 0, "input_bytes": MOSS_MAX_BYTES}
    config = {
        "url": "http://s", "token": "x" * 32, "upstream_url": "http://u",
        "models": {bare: "exec-bare"}, "model_limits": {bare: limits}, "input_limits_version": 1,
    }
    monkeypatch.setenv("VVOICE_SCHEDULER_REQUIRED", "true")
    monkeypatch.setattr(admission, "configuration", lambda: config)
    assert admission.model_limits(MOSS_KEY) == limits
    assert admission.admission_key(MOSS_KEY) == bare
    assert admission.admission_key(bare) == bare
