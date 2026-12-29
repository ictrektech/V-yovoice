from __future__ import annotations

import json
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from stat import S_ISREG
from typing import Any

from .config import settings
from .model_checksums import verify_checksum

worker_files: ContextVar[dict[str, dict[str, str]] | None] = ContextVar("worker_model_files", default=None)


ASR_FACTORIES = {
    "from_transducer", "from_sense_voice", "from_funasr_nano", "from_qwen3_asr",
    "from_paraformer", "from_telespeech_ctc", "from_dolphin_ctc", "from_fire_red_asr_ctc",
    "from_medasr_ctc", "from_omnilingual_asr_ctc", "from_zipformer_ctc", "from_nemo_ctc",
    "from_nemo_canary", "from_whisper", "from_fire_red_asr", "from_cohere_transcribe",
    "from_moonshine", "from_moonshine_v2", "from_tdnn_ctc", "from_wenet_ctc", "seaco_onnx", "audio_cpp",
}
# Factories valid on OnlineRecognizer for streaming-capable ASR descriptors.
STREAMING_FACTORIES = {"from_transducer", "from_paraformer"}
SPEAKER_FACTORIES = {"speaker_embedding"}
TTS_FAMILIES = {"vits", "matcha", "kokoro", "zipvoice", "kitten", "pocket", "supertonic", "audio_cpp"}


def _read_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return value


def validate_descriptor(value: dict[str, Any], source: str = "descriptor") -> dict[str, Any]:
    key = str(value.get("key") or "").strip()
    kind = str(value.get("kind") or "").strip().lower()
    runtime = value.get("runtime")
    if not key or kind not in {"asr", "tts", "speaker", "music", "soundfont", "dialogue"} or not isinstance(runtime, dict):
        raise ValueError(f"{source}: key, kind(asr|tts|speaker|music|soundfont|dialogue), and runtime are required")
    if kind in {"music", "soundfont"} and runtime.get("family") != "audio_cpp":
        raise ValueError(f"{source}: music and soundfont descriptors require audio.cpp")
    streaming = bool(value.get("streaming", False))
    if kind == "asr":
        factory = runtime.get("factory")
        if streaming:
            if factory not in STREAMING_FACTORIES:
                raise ValueError(f"{source}: streaming ASR factory {factory!r} is not supported by OnlineRecognizer")
        elif factory not in ASR_FACTORIES:
            raise ValueError(f"{source}: unsupported ASR factory {factory!r}")
    if kind == "tts":
        if streaming:
            raise ValueError(f"{source}: streaming is only valid for ASR models")
        if runtime.get("family") not in TTS_FAMILIES:
            raise ValueError(f"{source}: unsupported TTS family {runtime.get('family')!r}")
    if kind == "speaker":
        if streaming:
            raise ValueError(f"{source}: streaming is only valid for ASR models")
        if runtime.get("factory") not in SPEAKER_FACTORIES:
            raise ValueError(f"{source}: unsupported speaker factory {runtime.get('factory')!r}")
    if kind == "dialogue" and runtime.get("engine") != "speech.cpp":
        raise ValueError(f"{source}: dialogue descriptors require speech.cpp")
    files = runtime.get("files")
    if not isinstance(files, dict) or not files:
        raise ValueError(f"{source}: runtime.files must be a non-empty object")
    for field, relative in files.items():
        path = Path(str(relative))
        if path.is_absolute() or ".." in path.parts:
            raise ValueError(f"{source}: invalid runtime file {field}={relative}")
    return value


@lru_cache(maxsize=1)
def catalog() -> list[dict[str, Any]]:
    value = _read_json(settings.catalog_path)
    models = value.get("models")
    if not isinstance(models, list):
        raise ValueError("catalog models must be a list")
    from .creative import models as creative_models
    models = [*models, *(entry for entry in creative_models(include_non_speech=True)
                         if entry["kind"] == "tts" or entry["family"] == "moss_transcribe_diarize")]
    result = [validate_descriptor(item, f"catalog.models[{index}]") for index, item in enumerate(models)]
    keys = [item["key"] for item in result]
    if len(keys) != len(set(keys)):
        raise ValueError("catalog model keys must be unique")
    return result


def model_root(item: dict[str, Any], modelhub_root: Path | None = None) -> Path:
    source = str(item.get("source") or "ms")
    repo = str(item.get("remote_repo") or item["modelscope_repo"])
    return (modelhub_root or settings.modelhub_root) / "export" / source / repo / "current"


def descriptor_for(item: dict[str, Any], root: Path | None = None) -> dict[str, Any]:
    root = root if root is not None else model_root(item)
    local = root / "vvoice-model.json"
    if local.is_file():
        descriptor = validate_descriptor(_read_json(local), str(local))
        merged = dict(item)
        merged.update(descriptor)
        runtime = dict(item["runtime"])
        runtime.update(descriptor["runtime"])
        runtime["files"] = {**item["runtime"].get("files", {}), **descriptor["runtime"].get("files", {})}
        runtime["options"] = {
            **item["runtime"].get("options", {}),
            **descriptor["runtime"].get("options", {}),
        }
        merged["runtime"] = runtime
        return merged
    return item


def resolve_files(item: dict[str, Any], root: Path | None = None) -> dict[str, str]:
    verified = worker_files.get()
    if verified is not None and item["key"] in verified:
        return verified[item["key"]]
    root = (root or model_root(item)).resolve()
    resolved: dict[str, str] = {}
    alternates = item["runtime"].get("alternate_files") or {}
    for field, relative in item["runtime"]["files"].items():
        candidates = [str(relative), *[str(part) for part in alternates.get(field, []) if part]]
        targets = None
        last_error: Exception | None = None
        for candidate in candidates:
            parts = []
            try:
                for part in candidate.split(","):
                    target = (root / part).resolve()
                    if target != root and root not in target.parents:
                        raise ValueError(f"model file escapes repository: {part}")
                    if not target.exists():
                        raise FileNotFoundError(target)
                    parts.append(str(target))
                targets = parts
                break
            except (OSError, ValueError) as exc:
                last_error = exc
        if targets is None:
            if last_error is not None:
                raise last_error
            raise FileNotFoundError(str(relative))
        resolved[field] = ",".join(targets)
    return resolved


def shared_files_for(item: dict[str, Any], root: Path | None = None) -> list[dict]:
    """仅接受当前或固定的上一版清单；真正使用前仍验证完整摘要。"""
    current = item.get("shared_files", [])
    previous = item.get("previous_shared_files", [])
    root = root if root is not None else model_root(item)
    for files in [current, previous]:
        if files and all(_has_sized_file(root, item, f) for f in files):
            return files
    return current


def _has_sized_file(root: Path, item: dict[str, Any], file: dict[str, Any]) -> bool:
    names = [file["path"]]
    alt_map = item.get("runtime", {}).get("alternate_files") or {}
    runtime_files = item.get("runtime", {}).get("files") or {}
    for field, rel in runtime_files.items():
        if rel == file["path"]:
            names.extend(alt_map.get(field, []))
    for name in names:
        path = (root / name).resolve()
        try:
            if path.is_relative_to(root.resolve()) and path.is_file() and path.stat().st_size == file["size"]:
                return True
        except OSError:
            continue
    return False


def model_files_ready(item: dict[str, Any]) -> tuple[bool, str]:
    """Check the merged catalog/installed descriptor without loading a model."""
    root = model_root(item)
    try:
        snapshot = root.resolve()
        merged = descriptor_for(item, snapshot)
        resolve_files(merged, snapshot)
        for file in shared_files_for(item, snapshot):
            candidates = [file["path"]]
            runtime_files = (merged.get("runtime") or {}).get("files") or {}
            alt_map = (merged.get("runtime") or {}).get("alternate_files") or {}
            for field, rel in runtime_files.items():
                if rel == file["path"]:
                    candidates.extend(alt_map.get(field, []))
            path = None
            for candidate in candidates:
                target = (snapshot / candidate).resolve()
                if target.is_relative_to(snapshot) and target.is_file() and target.stat().st_size == file["size"]:
                    path = target
                    break
            if path is None:
                raise ValueError(f"shared model file size mismatch: {file['path']}")
            stat = path.stat()
            if not S_ISREG(stat.st_mode) or stat.st_size != file["size"]:
                raise ValueError("shared model file size mismatch")
            if not verify_checksum(snapshot, path, root / file["path"], file["sha256"], settings.data_dir):
                raise ValueError(f"shared model file checksum mismatch: {file['path']}")
        if root.resolve() != snapshot:
            raise ValueError("shared model snapshot changed during verification")
    except (OSError, ValueError) as exc:
        return False, str(exc)
    return True, ""


def find_model(key: str, kind: str | None = None) -> dict[str, Any]:
    for item in catalog():
        if item["key"] == key and (kind is None or item["kind"] == kind):
            return descriptor_for(item)
    # 兼容调用方使用 MOSS 裸目录 ID（例如远端节点未加 audiocpp- 前缀的 model_id）。
    if key == "moss-transcribe-diarize-q8":
        return find_model("audiocpp-moss-transcribe-diarize-q8", kind)
    raise KeyError(key)
