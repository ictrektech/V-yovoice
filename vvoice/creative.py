"""audio.cpp 模型目录映射；权重统一由 V-Scheduler 内置模型仓库安装。"""
from __future__ import annotations

import json
import io
import os
from pathlib import Path

REPOSITORY = "vivibit/v-voice-audiocpp-gguf"


def speech_capabilities(row: dict) -> list[str]:
    family, variant = row["family"], row.get("variant", "")
    if family == "qwen3_tts":
        return ["voice_cloning"] if variant == "base" else ["voice_design"] if variant == "voicedesign" else ["builtin_voices", "voice_instruction"]
    if family in {"omnivoice", "voxcpm2", "breeze_tts", "ming3_tts"}:
        return ["voice_cloning", "voice_design"]
    if family == "plapre":
        return ["builtin_voices", "voice_cloning"]
    if family in {"xtts_v2", "fish_drama3"}:
        return ["voice_cloning"]
    if family in {"kokoro_tts", "voxtral_tts", "gradium_phonon"}:
        return ["builtin_voices"]
    return ["voice_cloning", "emotion_control"]


def synthesize(item: dict, text: str, voice: str, speed: float, language: str = "", **options):
    import httpx
    import soundfile as sf
    from fastapi import HTTPException
    from .admission import current
    token = os.getenv("VVOICE_STUDIO_INTERNAL_TOKEN", "")
    if len(token) < 32:
        raise HTTPException(503, "Creative speech runtime unavailable")
    try:
        response = httpx.post("http://127.0.0.1:7080/internal/speech", json={
            "model": item["runtime"]["model_id"], "text": text, "voice": voice, "speed": speed,
            "language": language, **options,
        }, headers={"Authorization": f"Bearer {token}"}, timeout=1800)
    except httpx.HTTPError:
        execution = current.get()
        if execution is not None:
            execution.uncertain = True
        raise HTTPException(503, "Creative speech stop state is unknown") from None
    if response.status_code != 200:
        raise HTTPException(422, "Creative speech model needs ready weights and valid reference/voice settings")
    samples, rate = sf.read(io.BytesIO(response.content), dtype="float32")
    if samples.ndim > 1:
        samples = samples.mean(axis=1)
    return samples, int(rate)


def _own_files(row: dict) -> list[dict]:
    files = [dict(file) for file in row.get("files") or [{
        "path": row["remotePath"] or f"imports/{row['id']}.gguf",
        "size": row["size"],
        "sha256": row["sha256"],
    }]]
    if row.get("repo"):
        files = [{**file, "path": model_file_path(row, file)} for file in files]
    return files


def model_file_path(row: dict, file: dict) -> str:
    """ModelScope 共享仓库内的目标路径；与 publish_creative_models.py 及 Go sharedModel 保持一致。"""
    relative = file.get("path") or f"imports/{row['id']}.gguf"
    return f"mirrors/{row['repo']}/{relative}" if row.get("repo") else relative


def _package_files(row: dict, by_id: dict[str, dict], seen: set[str] | None = None) -> list[dict]:
    seen = set() if seen is None else set(seen)
    if row["id"] in seen:
        return []
    seen.add(row["id"])
    files = _own_files(row)
    for dependency in row.get("dependencies", []):
        target = by_id.get(dependency)
        if target is None:
            raise ValueError(f"unknown model dependency: {dependency}")
        files.extend(_package_files(target, by_id, seen))
    result, paths = [], set()
    for file in files:
        key = file["path"]
        if key in paths:
            prior = next(item for item in result if item["path"] == key)
            if prior.get("size") != file.get("size") or prior.get("sha256") != file.get("sha256"):
                raise ValueError(f"conflicting shared file path: {key}")
            continue
        paths.add(key)
        result.append(file)
    return result


def _alternate_files(row: dict, by_id: dict[str, dict]) -> dict[str, list[str]]:
    """文件级 repo 指向其他来源仓库时，兼容曾按 mirrors/<repo>/<path> 发布的历史布局。"""
    alternates: dict[str, list[str]] = {}
    package = _package_files(row, by_id)
    default_repo = "audio-cpp/audio.cpp-gguf"

    def visit(current: dict, seen: set[str]) -> None:
        if current["id"] in seen:
            return
        seen.add(current["id"])
        raw = current.get("files") or [{"path": current["remotePath"]}]
        for entry in raw:
            target = model_file_path(current, entry)
            source_repo = entry.get("repo")
            if source_repo and source_repo != (current.get("repo") or default_repo) and entry.get("path"):
                legacy = f"mirrors/{source_repo}/{entry['path']}"
                index = next((i for i, item in enumerate(package) if item["path"] == target), None)
                if index is not None and legacy != target:
                    alternates[f"file_{index}"] = [legacy]
        for dep in current.get("dependencies", []):
            visit(by_id[dep], seen)

    visit(row, set())
    return alternates


def models(include_non_speech: bool = False) -> list[dict]:
    root = Path(__file__).resolve().parents[1]
    source = root / "internal" / "catalog" / "catalog.json"
    if not source.is_file():
        source = root / "catalog" / "audio-cpp.json"
    if not source.is_file():
        return []
    selection_path = root / "internal" / "catalog" / "vos.json"
    if not selection_path.is_file():
        selection_path = root / "catalog" / "audio-cpp-vos.json"
    selection = json.loads(selection_path.read_text())
    previous_path = source.with_name("previous-model-files.json")
    previous = {row["id"]: row for row in json.loads(previous_path.read_text())} if previous_path.is_file() else {}
    rows = json.loads(source.read_text())["models"]
    by_id = {row["id"]: row for row in rows}
    result = []
    for row in rows:
        kind = {
            "gen": "music", "instrument": "soundfont", "midi": "midi",
            "align": "align", "asr": "asr", "sep": "separation",
        }.get(row.get("task"), "tts")
        non_speech = kind != "tts"
        if non_speech and not include_non_speech:
            continue
        # 仅导入模型由管理员校验原文件后发布到同一 ModelScope 仓库，不能伪造下载来源。
        primary_files = _own_files(row)
        files = _package_files(row, by_id)
        old = previous.get(row["id"])
        old_files = []
        if old:
            old_entries = old.get("files") or [{"path": row.get("remotePath") or "", "size": old["size"], "sha256": old["sha256"]}]
            old_files = [{**f, "path": model_file_path(row, f)} for f in old_entries]
        voices = row.get("voices") or (["Vivian", "Serena", "Uncle_Fu", "Dylan", "Eric", "Ryan", "Aiden", "Ono_Anna", "Sohee"] if row.get("variant") == "customvoice" else [])
        is_moss = row["family"] == "moss_transcribe_diarize"
        description = (
            "Multi-speaker transcription with speaker labels and word alignment (2.26 GB)."
            if is_moss else
            "Creative speech synthesis through audio.cpp." if kind == "tts" else f"Audio.cpp {kind} model."
        )
        runtime_files = {f"file_{i}": f["path"] for i, f in enumerate(files)}
        alternates = _alternate_files(row, by_id)
        result.append({
            "key": f"audiocpp-{row['id']}", "name": f"{row['name']} {row['precision']}",
            "kind": kind, "family": row["family"], "backend": "audio.cpp",
            "description": description,
            "capabilities": (["speaker_diarization"] if row["family"] == "moss_transcribe_diarize"
                             else [row["task"]] if non_speech else speech_capabilities(row)),
            **({"translation": False, "streaming": False,
                "timestamps": {"word": True, "segment": True, "source": "aligner"},
                "hotwords": {"supported": False}}
               if row["family"] == "moss_transcribe_diarize" else {}),
            "import_required": not bool(row.get("remotePath")),
            "languages": [], "modelscope_repo": selection["modelscope_repo"],
            # ASR 模型与原生目录一致使用 runtime.family 标识模型家族，factory 标识运行时入口。
            "runtime": {"family": row["family"] if is_moss else "audio_cpp", "model_id": row["id"],
                        **({"factory": "audio_cpp"} if row["family"] == "moss_transcribe_diarize" else {}),
                        "files": runtime_files,
                        **({"alternate_files": alternates} if alternates else {})},
            "primary_shared_files": primary_files, "shared_files": files, "previous_shared_files": old_files,
            "dependencies": row.get("dependencies", []), "auxiliary": bool(row.get("auxiliary")),
            "voices": {v: {"language": "", "sid": i} for i, v in enumerate(voices or ["default"])},
        })
    return result
