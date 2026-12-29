"""跨模块联调回归：裸 key 归一、远端任务隔离、推理子进程回收与分发索引完整性。"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import stat
import sys
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient

from vvoice import main, runtime, worker_models

MOSS_KEY = "audiocpp-moss-transcribe-diarize-q8"
MOSS_BARE_KEY = "moss-transcribe-diarize-q8"
ROOT = Path(__file__).resolve().parents[1]

_spec = importlib.util.spec_from_file_location("publisher_integration", ROOT / "scripts/publish_creative_models.py")
publisher = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(publisher)


def test_bare_moss_key_unloads_and_transcribes_shared_instance(monkeypatch):
    monkeypatch.delenv("VVOICE_SCHEDULER_REQUIRED", raising=False)
    captured: dict = {}

    class FakeRecognizer:
        closed = False

        def __init__(self):
            self.closed = False

        def transcribe(self, samples, rate, language="", hotwords=None):
            captured["rate"] = rate
            return {
                "text": "你好",
                "lang": "zh",
                "segments": [{"id": 0, "speaker": "S01", "text": "你好", "start": 0.0, "end": 0.5}],
                "words": [{"word": "你好", "start": 0.0, "end": 0.5}],
            }

        def close(self):
            self.closed = True

    instance = FakeRecognizer()
    monkeypatch.setattr("vvoice.audiocpp.AudioCppRecognizer", lambda *a, **k: instance)
    monkeypatch.setattr("vvoice.catalog.model_files_ready", lambda _: (True, ""))
    monkeypatch.setattr(runtime, "resolve_files", lambda item: {
        "file_0": f"/models/{item['runtime']['model_id']}.gguf",
        "file_1": "/models/qwen3-forced-aligner-0.6b-q8_0.gguf",
    })
    runtime.registry.unload()
    try:
        first = runtime.transcribe(MOSS_KEY, np.zeros(16000, dtype=np.float32), 16000)
        second = runtime.transcribe(MOSS_BARE_KEY, np.zeros(16000, dtype=np.float32), 16000)
        assert first["segments"][0]["speaker"] == "S01" and second["text"] == "你好"
        assert instance.closed is False  # 裸 key 与完整 key 复用同一个已加载实例
        client = TestClient(main.app)
        assert client.post(f"/api/v1/models/{MOSS_BARE_KEY}/unload").status_code == 200
        assert instance.closed is True
    finally:
        runtime.registry.unload()


def test_moss_is_not_registered_as_remote_workbench_bundle():
    assert MOSS_KEY not in worker_models.workbench_models()
    # MOSS 在 catalog() 中作为 ASR 模型，而非 workbench_models 的 voice.workbench 包；
    # 直接调用 worker 模型分发时不能因为 creative_catalog 合并了 MOSS 就把它归入 WORKBENCH。
    assert worker_models.WORKBENCH != worker_models.TRANSCRIBE


def test_audiocpp_drains_stderr_and_kills_stuck_process_on_timeout(tmp_path, monkeypatch):
    """真实 Python 子进程先向 stderr 写 3 MB 日志再响应健康检查；若不排空管道，子进程会卡死无法启动。"""
    import subprocess
    import textwrap

    script = tmp_path / "fake_server.py"
    script.write_text(textwrap.dedent("""
        import json, sys
        from http.server import BaseHTTPRequestHandler, HTTPServer
        cfg = json.load(open(sys.argv[sys.argv.index('--config') + 1], encoding='utf-8'))
        port = cfg['port']
        sys.stderr.buffer.write(b'warmup log line\\n' * 160000)
        sys.stderr.buffer.flush()
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = b'{"status":"ok"}'
                self.send_response(200)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            def do_POST(self):
                length = int(self.headers.get('Content-Length', '0'))
                self.rfile.read(length)
                sys.stderr.buffer.write(b'inference log line\\n' * 160000)
                sys.stderr.buffer.flush()
                import time
                time.sleep(30)
            def log_message(self, *args):
                pass
        HTTPServer(('127.0.0.1', port), Handler).serve_forever()
    """), encoding="utf-8")

    real_popen = subprocess.Popen
    monkeypatch.setattr("vvoice.audiocpp.subprocess.Popen",
                        lambda *args, **kwargs: real_popen([sys.executable, str(script), *args[0][1:]], **kwargs))
    monkeypatch.setattr("vvoice.audiocpp.Path.is_file", lambda self: True if str(self).endswith("fake-audiocpp") else Path.is_file(self))

    from vvoice.audiocpp import AudioCppRecognizer
    rec = AudioCppRecognizer(str(script), "moss_transcribe_diarize", "cpu", 1,
                             server_bin="fake-audiocpp", aligner_path=str(script))
    try:
        assert rec.is_alive()
        with pytest.raises(RuntimeError, match="request failed"):
            rec._run(np.zeros(16000, dtype=np.float32), 16000, "index", {"text": ""}, timeout=1.0)
        # 超时后必须销毁卡住的推理子进程，不能留下占着显存的后台进程。
        deadline = __import__("time").monotonic() + 5
        while rec._proc.poll() is None and __import__("time").monotonic() < deadline:
            __import__("time").sleep(0.05)
        assert rec._proc.poll() is not None
        assert rec.is_alive() is False
    finally:
        rec.close()


def test_partial_publish_preserves_remote_source_index_and_sha256sums(tmp_path, monkeypatch):
    moss_file = {
        "path": "MOSS-Transcribe-Diarize-GGUF/moss-transcribe-diarize-q8_0.gguf",
        "size": 4, "sha256": "a" * 64, "family": "moss_transcribe_diarize", "import_only": False,
    }
    aligner_file = {
        "path": "Qwen3-ForcedAligner-0.6B-GGUF/qwen3-forced-aligner-0.6b-q8_0.gguf",
        "size": 4, "sha256": "b" * 64, "family": "qwen3_forced_aligner", "import_only": False,
    }
    old_other = {"path": "Kokoro/kokoro.gguf", "size": 10, "sha256": "c" * 64, "family": "kokoro_tts"}
    remote_files = [
        SimpleNamespace(path=moss_file["path"], size=4, sha256="a" * 64),
        SimpleNamespace(path=aligner_file["path"], size=4, sha256="b" * 64),
        SimpleNamespace(path=old_other["path"], size=10, sha256="c" * 64),
    ]
    uploaded: dict = {}

    class FakeHub:
        def __init__(self, *args, **kwargs):
            pass

        def get_repo(self, *args, **kwargs):
            return True

        def list_repo_files(self, repo, kind):
            return remote_files

        def download_file(self, repo, kind, file_path, cache_dir=None, **kwargs):
            target = Path(cache_dir) / file_path.replace("/", "_")
            if file_path == "source-index.json":
                target.write_text(json.dumps([old_other, {**moss_file, "sha256": "0" * 64}]), encoding="utf-8")
            elif file_path == "SHA256SUMS":
                target.write_text(f"{'c' * 64}  {old_other['path']}\n{'0' * 64}  {moss_file['path']}\n", encoding="utf-8")
            else:
                raise FileNotFoundError(file_path)
            return str(target)

        def upload_folder(self, repo, kind, folder, **kwargs):
            folder = Path(folder)
            uploaded["index"] = json.loads((folder / "source-index.json").read_text(encoding="utf-8"))
            uploaded["sums"] = (folder / "SHA256SUMS").read_text(encoding="utf-8")
            uploaded["notices"] = (folder / "THIRD_PARTY_NOTICES.md").is_file()

    monkeypatch.setitem(sys.modules, "modelscope_hub", SimpleNamespace(HubApi=FakeHub))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(publisher, "file_specs", lambda: [moss_file, aligner_file])
    monkeypatch.setattr(publisher, "KNOWN_LICENSES", {
        "moss_transcribe_diarize": {"path": "moss-license", "sha256": "d" * 64, "source_urls": ["https://example.invalid/moss"]},
        "qwen3_forced_aligner": {"path": "qwen3-license", "sha256": "e" * 64, "source_urls": ["https://example.invalid/qwen"]},
    })

    # 预先在暂存目录放一份匹配本地 KNOWN_LICENSES 摘要的许可文本，避免测试发起网络下载。
    build_root = tmp_path / "dev" / "build" / "moss-pub"
    weights = build_root / "weights"
    (weights / "licenses").mkdir(parents=True)
    (weights / "licenses" / "moss-license").write_bytes(b"x" * 200)
    (weights / "licenses" / "qwen3-license").write_bytes(b"y" * 200)
    # 用实际文件摘要替换 KNOWN_LICENSES 中的 sha256。
    import hashlib
    publisher.KNOWN_LICENSES["moss_transcribe_diarize"]["sha256"] = hashlib.sha256((weights / "licenses" / "moss-license").read_bytes()).hexdigest()
    publisher.KNOWN_LICENSES["qwen3_forced_aligner"]["sha256"] = hashlib.sha256((weights / "licenses" / "qwen3-license").read_bytes()).hexdigest()

    cred = tmp_path / "cred.json"
    cred.write_text(json.dumps({"modelscope": "token"}), encoding="utf-8")
    real_stat = Path.stat

    def fake_stat(self, *args, **kwargs):
        info = real_stat(self, *args, **kwargs)
        if self == cred:
            return SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_size=info.st_size)
        return info

    monkeypatch.setattr(Path, "stat", fake_stat)
    monkeypatch.setattr(sys, "argv", [
        "publisher", "--build-root", str(build_root), "--credentials", str(cred),
        "--model", "moss-transcribe-diarize-q8", "--audit-only", "--publish",
    ])
    # --model 过滤依赖 publisher.file_specs() 的内部路径，这里同步模拟 catalog.json 中仅含 MOSS 及其依赖的筛选结果。
    monkeypatch.setattr(publisher.platform, "system", lambda: "Linux")
    real_read = Path.read_text

    def fake_read(self, *args, **kwargs):
        if self.name == "catalog.json" and self.parent.name == "catalog":
            return json.dumps({
                "revision": "r" * 40,
                "models": [
                    {"id": "moss-transcribe-diarize-q8", "family": "moss_transcribe_diarize",
                     "remotePath": moss_file["path"], "size": 4, "sha256": moss_file["sha256"],
                     "dependencies": ["qwen3-forced-aligner-0.6b-q8"]},
                    {"id": "qwen3-forced-aligner-0.6b-q8", "family": "qwen3_forced_aligner",
                     "remotePath": aligner_file["path"], "size": 4, "sha256": aligner_file["sha256"]},
                ],
            })
        return real_read(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", fake_read)
    publisher.main()

    paths = {row["path"]: row for row in uploaded["index"]}
    assert old_other["path"] in paths, "局部发布不能从 source-index.json 中删掉其他模型的条目"
    assert paths[moss_file["path"]]["sha256"] == moss_file["sha256"]
    assert len(uploaded["index"]) == 3
    assert f"{old_other['sha256']}  {old_other['path']}" in uploaded["sums"]
    assert f"{moss_file['sha256']}  {moss_file['path']}" in uploaded["sums"]
    assert "0" * 64 not in uploaded["sums"]
