"""完整镜像必须通过匿名目录审计；缺文件或摘要不符时拒绝完成发布。"""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "creative_publisher", Path(__file__).resolve().parents[1] / "scripts/publish_creative_models.py"
)
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)


def test_upstream_model_files_remain_complete():
    files = publisher.file_specs()
    rows = json.loads((ROOT / "internal/catalog/catalog.json").read_text(encoding="utf-8"))["models"]
    expected_paths = set()
    for row in rows:
        for entry in row.get("files") or [{"path": row["remotePath"], "size": row["size"], "sha256": row["sha256"]}]:
            rel = entry["path"] or f"imports/{row['id']}.gguf"
            expected_paths.add(f"mirrors/{row['repo']}/{rel}" if row.get("repo") else rel)
    assert {f["path"] for f in files} == expected_paths
    assert sum(file["import_only"] for file in files) == 2
    assert len({file["path"] for file in files}) == len(files)
    assert all(file["family"] for file in files)
    assert sum("Qwen3-ForcedAligner" in file["path"] for file in files) == 1
    assert any(file["family"] == "qwen3_asr" for file in files)
    assert any(file["path"] == "CosyVoice3-GGUF/cosyvoice3-q8_0.gguf" for file in files)


def test_file_level_repo_and_revision_fall_back_correctly(monkeypatch):
    rows = [
        {
            "id": "pkg", "family": "asr_family", "repo": None,
            "remotePath": "Main/main.gguf", "size": 2, "sha256": "a" * 64,
            "revision": "model-rev",
            "files": [
                {"repo": "other/repo", "revision": "file-rev", "path": "pkg/a.gguf", "size": 1, "sha256": "1" * 64},
                {"path": "pkg/b.gguf", "size": 1, "sha256": "2" * 64},
            ],
        },
        {
            "id": "shared-owner", "family": "other_family", "repo": "ns/repo",
            "remotePath": "m.gguf", "size": 1, "sha256": "1" * 64,
            "files": [
                {"path": "m.gguf", "size": 1, "sha256": "1" * 64, "revision": "ns-rev"},
            ],
        },
    ]
    monkeypatch.setattr(publisher, "REVISION", "default-rev")
    original_read = Path.read_text

    def fake_read(self, *args, **kwargs):
        if self.name == "catalog.json" and self.parent.name == "catalog":
            return json.dumps({"revision": "default-rev", "models": rows})
        return original_read(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", fake_read)
    specs = {item["path"]: item for item in publisher.file_specs()}
    # 文件级 repo 决定下载来源仓库与 revision 回退，但不改变与 Python 目录共享的目标路径命名空间。
    assert specs["pkg/a.gguf"]["repo"] == "other/repo"
    assert specs["pkg/a.gguf"]["revision"] == "file-rev"
    assert specs["pkg/b.gguf"]["repo"] == "audio-cpp/audio.cpp-gguf"
    assert specs["pkg/b.gguf"]["revision"] == "model-rev"
    assert specs["mirrors/ns/repo/m.gguf"]["repo"] == "ns/repo"
    assert specs["mirrors/ns/repo/m.gguf"]["revision"] == "ns-rev"


def test_shared_weight_conflict_raises(monkeypatch):
    rows = [
        {"id": "one", "family": "f1", "remotePath": "x.gguf", "size": 1, "sha256": "1" * 64},
        {"id": "two", "family": "f2", "remotePath": "x.gguf", "size": 2, "sha256": "2" * 64},
    ]
    original_read = Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: json.dumps({"models": rows})
                        if self.name == "catalog.json" and self.parent.name == "catalog" else original_read(self, *a, **k))
    with pytest.raises(ValueError, match="conflicting file"):
        publisher.file_specs()


def test_download_three_level_fallback(monkeypatch, tmp_path):
    payload = b"verified-model-bytes"
    digest = hashlib.sha256(payload).hexdigest()
    target = tmp_path / "out" / "model.gguf"
    spec = {
        "path": "model.gguf", "source_path": "src/model.gguf", "repo": "owner/repo",
        "revision": "commit-sha", "size": len(payload), "sha256": digest, "import_only": False,
    }
    calls = []

    class FakeHub:
        def list_repo_files(self, repo, kind):
            return []

        def download_file(self, repo, kind, file_path, **kwargs):
            calls.append(("ms", repo, file_path))
            raise RuntimeError("not on ModelScope")

    monkeypatch.setitem(sys.modules, "modelscope_hub", SimpleNamespace(HubApi=FakeHub))
    publisher.mirror_files.cache_clear()

    class FakeResponse(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()
            return False

    def fake_urlopen(request, timeout=None):
        url = request.full_url
        calls.append(("hf", url))
        if url.startswith("https://huggingface.co/"):
            raise OSError("unreachable")
        assert "commit-sha" in url
        return FakeResponse(payload)

    monkeypatch.setattr(publisher.urllib.request, "urlopen", fake_urlopen)
    publisher.download(spec, target, tmp_path / "cache", "")
    assert publisher.verified(target, spec)
    assert calls[-1] == ("hf", "https://hf-mirror.com/owner/repo/resolve/commit-sha/src/model.gguf")
    publisher.mirror_files.cache_clear()


def test_download_prefers_modelscope_mirror_by_hash(monkeypatch, tmp_path):
    payload = b"mirror-bytes"
    digest = hashlib.sha256(payload).hexdigest()
    src = tmp_path / "src.gguf"
    src.write_bytes(payload)
    target = tmp_path / "out" / "mirrors" / "other" / "model.gguf"
    spec = {
        "path": "mirrors/other/model.gguf", "source_path": "model.gguf", "repo": "other/repo",
        "revision": "rev", "size": len(payload), "sha256": digest, "import_only": False,
    }
    calls = []

    class FakeHub:
        def list_repo_files(self, repo, kind):
            return [SimpleNamespace(sha256=digest, size=len(payload), path="mirror/path.gguf")]

        def download_file(self, repo, kind, file_path, **kwargs):
            calls.append((repo, file_path, kwargs.get("expected_sha256")))
            return src

    monkeypatch.setitem(sys.modules, "modelscope_hub", SimpleNamespace(HubApi=FakeHub))
    monkeypatch.setattr(publisher.urllib.request, "urlopen", lambda *a, **k: pytest.fail("should not hit HF"))
    publisher.mirror_files.cache_clear()
    publisher.download(spec, target, tmp_path / "cache", "")
    assert publisher.verified(target, spec)
    assert calls == [("HereIsMark/audio.cpp-gguf", "mirror/path.gguf", digest)]
    publisher.mirror_files.cache_clear()


@pytest.mark.parametrize("mode", ["model", "downloadable"])
def test_model_plan_includes_dependencies(monkeypatch, capsys, mode):
    argv = ["publisher", "--build-root", "/tmp/unused", "--plan"]
    if mode == "model":
        argv += ["--model", "moss-transcribe-diarize-q8"]
    else:
        argv.append("--downloadable-only")
    monkeypatch.setattr(sys, "argv", argv)
    publisher.main()
    plan = json.loads(capsys.readouterr().out)
    paths = {f["path"] for f in plan["files"]}
    if mode == "model":
        assert paths == {
            "MOSS-Transcribe-Diarize-GGUF/moss-transcribe-diarize-q8_0.gguf",
            "Qwen3-ForcedAligner-0.6B-GGUF/qwen3-forced-aligner-0.6b-q8_0.gguf",
        }
    else:
        assert "MOSS-Transcribe-Diarize-GGUF/moss-transcribe-diarize-q8_0.gguf" in paths
        assert "Qwen3-ForcedAligner-0.6B-GGUF/qwen3-forced-aligner-0.6b-q8_0.gguf" in paths


@pytest.mark.parametrize("broken", [None, "missing", "hash", "size"])
def test_anonymous_audit_requires_every_downloadable_file(monkeypatch, tmp_path, capsys, broken):
    rows = [SimpleNamespace(path=file["path"], sha256=file["sha256"], size=file["size"])
            for file in publisher.file_specs() if not file["import_only"]]
    if broken == "missing":
        rows.pop()
    elif broken == "hash":
        rows[0].sha256 = "0" * 64
    elif broken == "size":
        rows[0].size -= 1

    class Hub:
        def list_repo_files(self, repo, kind):
            assert repo == "vivibit/v-voice-audiocpp-gguf" and kind == "model"
            return rows

    monkeypatch.setitem(sys.modules, "modelscope_hub", SimpleNamespace(HubApi=Hub))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(sys, "argv", ["publisher", "--build-root", str(tmp_path / "dev/build/audit"),
                                     "--downloadable-only", "--audit-only"])
    if broken:
        with pytest.raises(RuntimeError, match="Anonymous ModelScope verification failed"):
            publisher.main()
    else:
        publisher.main()
        assert f"Anonymous catalog audit passed: {len(rows)} files" in capsys.readouterr().out
