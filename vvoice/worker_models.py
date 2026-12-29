"""节点计算后端支持的模型、文件和任务类型。"""

import hashlib
from functools import lru_cache
from pathlib import Path, PurePosixPath

from .catalog import catalog, find_model, model_root, resolve_files, shared_files_for
from .creative import models as creative_catalog
from .worker_weights import CHUNK_BYTES

TRANSCRIBE = "voice.transcribe"
SYNTHESIZE = "voice.synthesize"
EMBED = "voice.speaker_embedding"
WORKBENCH = "voice.workbench"

SENSEVOICE = "sensevoice-int8"
SENSEVOICE_FILES = {"model": "model.int8.onnx", "tokens": "tokens.txt"}
SENSEVOICE_LIMITS = {"input_bytes": 2 << 20, "sample_rate": 48000, "duration_seconds": 20}
CHINESE_RULES = {"fst-phone": "phone.fst", "fst-date": "date.fst", "fst-number": "number.fst"}

MODELS = {
    SENSEVOICE: (TRANSCRIBE, SENSEVOICE_FILES, SENSEVOICE_LIMITS),
    "qwen3-asr-0.6b": (TRANSCRIBE, {"model": "qwen3-asr-0.6b-q8_0.gguf"}, SENSEVOICE_LIMITS),
    "qwen3-asr-1.7b": (TRANSCRIBE, {"model": "qwen3-asr-1.7b-q8_0.gguf"}, SENSEVOICE_LIMITS),
    "vits-zh": (SYNTHESIZE, {"model": "model.onnx", "tokens": "tokens.txt", "lexicon": "lexicon.txt", **CHINESE_RULES},
                {"text_characters": 500}),
    "matcha-zh": (SYNTHESIZE, {"acoustic_model": "model-steps-3.onnx", "vocoder": "vocos-22khz-univ.onnx",
                              "tokens": "tokens.txt", "lexicon": "lexicon.txt", **CHINESE_RULES},
                  {"text_characters": 500}),
    "speaker-campplus-zh-en": (EMBED, {"model": "3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx"},
                            SENSEVOICE_LIMITS),
}

MAX_OUTPUT_BYTES = 20 << 20
WORKBENCH_BUNDLE_LIMIT = 500 << 20


@lru_cache(maxsize=1)
def workbench_models():
    # workbench_models 仅面向 voice.workbench 原生工作台任务；MOSS 等 ASR 不能作为生成包上报。
    return {item["key"]: item for item in creative_catalog(include_non_speech=True)
            if item["kind"] != "asr"}


def model_spec(model_id: str):
    if model_id in MODELS:
        return MODELS[model_id]
    item = workbench_models()[model_id]
    files = {role: PurePosixPath(path).name for role, path in item["runtime"]["files"].items()}
    return WORKBENCH, files, {"bundle_bytes": WORKBENCH_BUNDLE_LIMIT}


def model_ids():
    return (*MODELS, *workbench_models())


def weight_files(model_id: str, modelhub_root: Path | None = None, scope: Path | None = None):
    creative = workbench_models().get(model_id)
    if creative:
        item = creative
    elif modelhub_root is not None:
        item = next((entry for entry in catalog() if entry["key"] == model_id), None)
        if item is None:
            raise KeyError(model_id)
    else:
        item = find_model(model_id)
    root = model_root(item, modelhub_root).resolve(strict=True)
    if scope is not None and not root.is_relative_to(scope):
        raise ValueError("模型目录越过共享范围")
    if creative:
        files = shared_files_for(item, root)
        paths = {f"file_{i}": (root / row["path"]).resolve() for i, row in enumerate(files)}
    else:
        paths = {role: Path(path) for role, path in resolve_files(item, root).items()}
    for name in item["runtime"].get("rule_fsts", []):
        rule = (root / name).resolve()
        paths[f"fst-{rule.stem}"] = rule
    if not all(path.is_relative_to(root) for path in paths.values()):
        raise ValueError("模型文件越过仓库范围")
    if {role: path.name for role, path in paths.items()} != model_spec(model_id)[1]:
        raise ValueError("模型文件与运行规范不符")
    records = []
    for role, path in paths.items():
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(CHUNK_BYTES), b""):
                digest.update(chunk)
        records.append({"file_id": role, "path": path.name, "size_bytes": path.stat().st_size,
                        "sha256": digest.hexdigest()})
    return records, paths
