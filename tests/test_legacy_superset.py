"""迁移门禁：原 V-Voice 0.0.12 的描述符及公开接口不允许被精选目录取代。"""
import hashlib
import json
from pathlib import Path

from vvoice.catalog import catalog
from vvoice.main import app


def test_every_legacy_descriptor_is_retained_unchanged():
    source = Path(__file__).resolve().parents[1] / "catalog" / "models.json"
    legacy = json.loads(source.read_text())["models"]
    legacy = [row for row in legacy if row["key"] not in {"haru-4b-q8", "cohere-transcribe-2.0"}]
    canonical = json.dumps(legacy, ensure_ascii=False, separators=(",", ":")).encode()
    assert hashlib.sha256(canonical).hexdigest() == "2470fcc25401a7bd5cd75e79d8cda995ea866997af865fae6773e1daaef52bbc"
    current = {row["key"]: row for row in catalog()}
    for old in legacy:
        assert current[old["key"]] == old
    assert set(current) > {row["key"] for row in legacy}


def test_legacy_public_routes_remain_available():
    actual = {(method, route.path) for route in app.routes for method in getattr(route, "methods", [])}
    expected = {
        ("GET", "/v1/models"), ("GET", "/api/v1/discovery"),
        ("POST", "/v1/audio/transcriptions"), ("POST", "/v1/audio/translations"),
        ("POST", "/v1/audio/speech"), ("GET", "/v1/audio/voices"),
        ("POST", "/v1/audio/streaming/transcriptions"),
        ("POST", "/v1/audio/speakers/identify"), ("POST", "/v1/audio/speakers/verify"),
        ("GET", "/api/v1/hotwords"), ("GET", "/api/v1/speakers"),
        ("GET", "/api/v1/models"), ("POST", "/transcribe"),
    }
    assert expected <= actual


def test_all_downloadable_yovoice_speech_precisions_are_projected():
    root = Path(__file__).resolve().parents[1]
    upstream = json.loads((root / "internal/catalog/catalog.json").read_text())["models"]
    expected = {"audiocpp-" + row["id"] for row in upstream
                if row.get("task") not in {"gen", "instrument", "midi", "align", "asr", "sep"}}
    actual = {row["key"] for row in catalog()}
    assert expected <= actual
    assert "audiocpp-qwen3-asr-0.6b-q8" not in actual
    assert not any("audiocpp-" + row["id"] in actual for row in upstream if row.get("task") == "sep")


def test_creator_management_also_includes_music_and_soundfonts():
    from vvoice.creative import models
    rows = models(include_non_speech=True)
    source = Path(__file__).resolve().parents[1] / "internal/catalog/catalog.json"
    assert {row["key"] for row in rows} == {
        "audiocpp-" + row["id"] for row in json.loads(source.read_text())["models"]
    }
    assert {"tts", "music", "soundfont"} <= {row["kind"] for row in rows}
    assert sum(row["import_required"] for row in rows) == 2


def test_forced_aligner_is_a_shared_dependency():
    from vvoice.creative import models
    rows = {row["key"]: row for row in models(include_non_speech=True)}
    aligner = rows["audiocpp-qwen3-forced-aligner-0.6b-q8"]
    assert aligner["auxiliary"] is True
    assert aligner["kind"] == "align"
    assert [file["path"] for file in aligner["shared_files"]] == [
        "Qwen3-ForcedAligner-0.6B-GGUF/qwen3-forced-aligner-0.6b-q8_0.gguf"
    ]
    for model_id in (
        "lyric-align-q8",
        "qwen3-asr-0.6b-q8",
        "qwen3-asr-1.7b-q8",
        "confucius4-r2t2-q8",
        "moss-transcribe-diarize-q8",
    ):
        model = rows["audiocpp-" + model_id]
        assert model["dependencies"] == ["qwen3-forced-aligner-0.6b-q8"]
        assert [file["path"] for file in model["primary_shared_files"]].count(
            "Qwen3-ForcedAligner-0.6B-GGUF/qwen3-forced-aligner-0.6b-q8_0.gguf"
        ) == 0
        assert [file["path"] for file in model["shared_files"]].count(
            "Qwen3-ForcedAligner-0.6B-GGUF/qwen3-forced-aligner-0.6b-q8_0.gguf"
        ) == 1
