from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Literal

import httpx
import numpy as np
from fastapi import (
    Body,
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Security,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.encoders import jsonable_encoder
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__
from .admission import (
    AdmissionMiddleware,
    Execution,
    admit_model,
    admission_key,
    model_limits,
    run_blocking,
    validate_inputs,
)
from .admission import (
    current as admission_current,
)
from .audio import (
    StreamingAudioLimitExceeded,
    StreamingPcmDecoder,
    decode_audio,
    decode_calibrated_audio,
    encode_audio,
)
from .admission import MOSS_MAX_DURATION_SECONDS, MOSS_MAX_INPUT_BYTES, MOSS_MODEL_KEY
from .catalog import catalog, find_model
from .config import settings
from .dialogue import manager as dialogue_manager
from .dialogue import router as dialogue_router
from .full_transcription import (
    RESPONSE_FORMATS,
    FullTranscriptionError,
    SpeechPart,
    cache_identity,
    decode_upload,
    full_transcription_metadata,
    segment_policy,
    split_parts,
)
from .hotwords import (
    HOTWORD_SET_FORMATS,
    MAX_HOTWORDS_FILE_BYTES,
    HotwordStore,
    merge_phrases,
    parse_hotwords,
    render_hotword_format,
)
from .modelhub import ImportRequiredError, cancel_model, dismiss_model_task, list_models, pull_model
from .runtime import (
    detect_provider,
    extract_embedding,
    feed_online_chunk,
    finish_online_stream,
    online_session,
    registry,
    synthesize,
    transcribe,
)
from .speakers import DEFAULT_IDENTIFY_THRESHOLD, SpeakerStore, open_speaker_store
from .streaming_worker import streaming_worker
from .transcript import normalize_transcript, subtitle

app = FastAPI(docs_url=None, title="V-Voice", version=__version__, description="Shared ASR and TTS APIs with ONNX and native audio.cpp inference")
app.include_router(dialogue_router)
if os.getenv("VVOICE_STUDIO_ENABLED") == "true":
    from .compute import router as compute_router

    app.include_router(compute_router)
if os.getenv("VVOICE_SCHEDULER_REQUIRED") == "true":
    app.add_middleware(AdmissionMiddleware)

hotword_store = HotwordStore(settings.data_dir)
speaker_store = open_speaker_store(settings.data_dir)


class SpeechRequest(BaseModel):
    model: str = Field(description="Ready TTS model key from /api/v1/discovery")
    input: str = Field(min_length=1, max_length=20000, description="Text to synthesize")
    voice: str = Field("default", description="Voice ID returned by /v1/audio/voices for this model")
    response_format: Literal["mp3", "opus", "aac", "flac", "wav", "pcm"] = Field(
        "mp3", description="Binary output audio format"
    )
    speed: float = Field(1.0, ge=0.25, le=4.0, description="Speech speed multiplier")
    language: str = Field("", description="Language code; empty uses the model/voice default")
    reference_audio: str = Field("", max_length=28_000_000, description="audio.cpp only: base64 reference audio; not a server file path")
    reference_text: str = Field("", max_length=2000, description="audio.cpp only: reference audio transcript")
    voice_description: str = Field("", max_length=500, description="audio.cpp only: voice design instruction")
    emotion_text: str = Field("", max_length=500, description="IndexTTS only: emotion instruction; requires emotion_control capability")
    emotion_strength: float = Field(0.6, ge=0, le=1, description="IndexTTS only: emotion strength")


@app.get("/health")
async def health():
    if os.getenv("VVOICE_STUDIO_ENABLED") == "true":
        import httpx
        try:
            async with httpx.AsyncClient(timeout=2) as client:
                response = await client.get("http://127.0.0.1:7080/health")
                response.raise_for_status()
        except httpx.HTTPError:
            raise HTTPException(503, "Creative workbench unavailable") from None
    return {"status": "ok", "version": settings.app_version, "provider": detect_provider()}


@app.get("/runtime-config.js", include_in_schema=False)
@app.get("/service/runtime-config.js", include_in_schema=False)
async def runtime_config():
    """Runtime-injected frontend config; APP_VERSION arrives as a container env var."""
    body = f'window.__APP_VERSION__="{settings.app_version}";\n'
    return Response(body, media_type="text/javascript")


@app.get("/ready")
async def ready():
    scheduler = {"configured": False}
    required = os.getenv("VVOICE_SCHEDULER_REQUIRED") == "true"
    if required:
        try:
            async with httpx.AsyncClient(timeout=2) as client:
                response = await client.get("http://127.0.0.1:7080/api/v1/scheduler/binding")
                if response.status_code == 200:
                    scheduler = response.json()
        except (httpx.HTTPError, ValueError):
            pass
    return {"ready": not required or scheduler.get("configured") is True,
            "model_hub_root": settings.modelhub_root.is_dir(), "scheduler": scheduler}


class SchedulerBindingDocument(BaseModel):
    """Server-to-server binding body; actual identity and revision checks live in the Go adapter."""
    protocol_version: Literal[1]
    binding_revision: int = Field(ge=1)
    app_id: Literal["com.ictrek.v-voice"]
    url: str = Field(description="Must match fixed VVOICE_SCHEDULER_URL. Default is http://v-scheduler:8080/scheduler/api/v1; v-router is a compatibility alias. The controller also listens at http://v-scheduler:38120/api/v1.")
    token: str = Field(min_length=32, max_length=4096, json_schema_extra={"writeOnly": True})
    executor_token: str = Field(min_length=32, max_length=4096, json_schema_extra={"writeOnly": True})
    upstream_url: str = Field(description="Must match V-Voice's advertised native upstream URL")
    models: dict[str, str]
    dialogue_models: dict[str, str] = Field(default_factory=dict)
    dialogue_limits: dict[str, dict[str, float]] = Field(default_factory=dict)
    gateway_executors: dict[str, str] = Field(default_factory=dict)
    secondary_models: dict[str, list[str]] = Field(default_factory=dict)
    input_limits_version: Literal[1] | None = None
    mixed_input_limits_version: Literal[1] | None = None
    legacy_unbounded_models: list[str] | None = Field(None, description="Explicit old approvals only; disjoint from model_limits, together covering models. Does not grant an executor or alter task types.")
    model_limits: dict[str, dict[str, float]] | None = None
    execution_settings: dict | None = Field(None, description="Optional calibrated runtime settings retained for binding-document compatibility.")


class WorkbenchCallDocument(BaseModel):
    """Document the existing private RPC without changing Go-side authorization or validation."""
    method: Literal[
        "state.get", "draft.save", "draft.delete", "generation.start", "generation.cue",
        "character.save", "character.preview", "character.delete", "character.discardPreview",
        "voice.fromGeneration", "voice.update", "voice.record", "timeline.import",
        "media.rename", "media.delete", "operation.cancel", "preferences.save",
        "model.download", "model.cancel", "model.forget", "runtime.unload", "diag.client",
    ]
    data: dict = Field(description="Method-specific payload. generation.start accepts a Draft with bare creator modelId; kind music or score selects music generation or soundfont rendering.")
    requestId: str = Field(pattern="^[0-9a-f]{32}$", description="Stable generation idempotency key; retry with identical data")


@app.get("/api/v1/about")
async def about():
    return {
        "app_id": settings.app_id,
        "app_version": settings.app_version,
        "profile": settings.profile,
        "provider": detect_provider(),
        "port": settings.port,
        "supported_asr_families": 20,
        "supported_tts_families": 7,
        "supported_speaker_families": 1,
        "streaming_asr": True,
        "max_loaded_models": settings.max_loaded_models,
        "max_concurrent_inference": settings.max_concurrent_inference,
        "max_concurrent_per_model": settings.max_concurrent_per_model,
    }


@app.get("/api/v1/discovery")
async def discovery():
    rows = await list_models()
    models = []
    for row in rows:
        if row["status"] != "ready":
            continue
        kind = row["kind"]
        if kind not in {"asr", "tts", "speaker"}:
            continue
        if kind == "speaker":
            models.append({
                "id": row["key"],
                "object": "model",
                "owned_by": "v-voice",
                "kind": "speaker",
                "capabilities": ["speaker", "speaker-identification", "speaker-verification"],
                "endpoints": ["audio/speakers", "audio/speakers/identify", "audio/speakers/verify"],
                "languages": row.get("languages") or [],
            })
            continue
        streaming = bool(row.get("streaming"))
        endpoints = (
            (["audio/transcriptions"] + (["audio/translations"] if row.get("translation", True) else [])) if kind == "asr" else ["audio/speech"]
        )
        capabilities = [
            kind,
            "transcription" if kind == "asr" else "speech",
            *(row.get("capabilities") or []),
            *(["hotwords"] if row.get("hotwords", {}).get("supported") else []),
            *(["streaming"] if streaming else []),
            *(
                ["word_timestamps", "segment_timestamps"]
                if row.get("timestamps", {}).get("word")
                else []
            ),
        ]
        if streaming:
            endpoints += ["audio/streaming/transcriptions", "audio/streaming/ws"]
        model = {
            "id": row["key"],
            "object": "model",
            "owned_by": "v-voice",
            "kind": kind,
            "capabilities": capabilities,
            "endpoints": endpoints,
            **({"hotwords": row["hotwords"]} if row.get("hotwords", {}).get("supported") else {}),
            **({"timestamps": row["timestamps"]} if row.get("timestamps") else {}),
            **(
                {
                    "streaming": {
                        "supported": True,
                        "transports": ["http-chunked", "websocket"],
                        "hotwords": bool(row.get("hotwords", {}).get("supported")),
                    }
                }
                if streaming
                else {}
            ),
            **(
                {
                    "voices": {
                        "endpoint": f"/v1/audio/voices?model={row['key']}",
                        "default": "default",
                        "count": len(row.get("voices") or {}),
                    }
                }
                if kind == "tts"
                else {}
            ),
        }
        models.append(model)
    contract = scheduler_contract()
    contract["dialogue_models"] = [
        {"id": row["key"], "task_type": "model.dialogue"}
        for row in rows
        if row["kind"] == "dialogue" and row["status"] == "ready"
    ]
    return {
        "service_id": "v-voice",
        "name": "V-Voice",
        "protocol": "openai",
        "visibility": "public",
        "multi_tenant": False,
        "authentication": "none",
        "base_url": "http://v-voice-backend:7070/v1",
        "health_path": "/health",
        "models": models,
        "scheduler": contract,
    }


def scheduler_contract() -> dict:
    """声明接入能力，不在发现结果中提供凭据或自报可直接信任的资源预算。"""
    root = Path(__file__).resolve().parents[1]
    creative = root / "internal" / "catalog" / "catalog.json"
    if not creative.is_file():
        creative = root / "catalog" / "audio-cpp.json"
    asynchronous = json.loads(creative.read_text())["models"] if creative.is_file() else []
    return {
        "protocol_version": 1,
        "input_limits_version": 1,
        "mixed_input_limits_version": 1,
        "app_id": settings.app_id,
        "binding_endpoint": "/api/v1/scheduler/binding",
        "lifecycle_protocol_version": 1,
        "executor_base_url": "http://v-voice-backend:7070",
        "upstream_url": "http://v-voice-backend:7070/v1",
        "sync_models": [{"id": row["key"], "kind": row["kind"], "task_type": "model.infer"}
                        for row in catalog() if row["kind"] in {"asr", "tts", "speaker"}],
        "dialogue_models": [{"id": row["key"], "task_type": "model.dialogue"}
                            for row in catalog() if row["kind"] == "dialogue"],
        "async_models": [{"id": row["id"], "family": row["family"], "task_type": "voice.generate",
                          "weight_bytes": row["size"]} for row in asynchronous],
        "num_threads": settings.num_threads,
        "max_concurrent_inference": settings.max_concurrent_inference,
        "cpu_models": list(settings.cpu_models),
        "provider": detect_provider(),
    }


@app.get("/api/v1/models")
async def managed_models():
    rows = [{**row, "loaded": registry.is_loaded(row["key"])} for row in await list_models()]
    for row in rows:
        if row["kind"] == "asr" and row["status"] == "ready":
            try:
                model_limits(row["key"])
                row["inference_ready"] = True
            except HTTPException as exc:
                row.update(inference_ready=False, inference_error=exc.detail)
    return rows


@app.get("/api/v1/models/{key}/input-limits")
async def input_limits(key: str):
    try:
        find_model(_asr_model_key(key), "asr")
    except KeyError:
        raise HTTPException(404, "ASR model not found") from None
    return {
        "limits": model_limits(key),
        "max_upload_bytes": settings.max_upload_mb * 1024 * 1024,
        "full_transcription": full_transcription_metadata(),
    }


@app.get("/api/v1/creative-models")
async def creative_model_inventory():
    """All creator precisions and soundfonts; management metadata, not speech discovery."""
    from .creative import models as creative_models
    return await list_models(creative_models(include_non_speech=True))


@app.post("/api/v1/models/{key}/pull", status_code=202)
async def pull(key: str, request: Request, force: bool = False):
    try:
        return await pull_model(key, force)
    except KeyError:
        raise HTTPException(status_code=404, detail="model not found") from None
    except ImportRequiredError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except Exception as exc:
        raise HTTPException(status_code=502, detail="V-Scheduler model download failed") from exc


@app.post("/api/v1/models/{key}/stop")
async def stop(key: str, request: Request):
    try:
        return await cancel_model(key)
    except KeyError:
        raise HTTPException(status_code=404, detail="model not found") from None
    except Exception as exc:
        raise HTTPException(status_code=502, detail="V-Scheduler model download cancellation failed") from exc


@app.post("/api/v1/models/{key}/dismiss")
async def dismiss(key: str, request: Request):
    try:
        return await dismiss_model_task(key)
    except KeyError:
        raise HTTPException(status_code=404, detail="model not found") from None
    except Exception as exc:
        raise HTTPException(status_code=502, detail="V-Scheduler model task cleanup failed") from exc


@app.post("/api/v1/models/{key}/unload")
async def unload(key: str, request: Request):
    registry.unload(_asr_model_key(key))
    return {"status": "unloaded", "model": key}


class HotwordSetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64, description="Display name of the hotword set")
    phrases: list[str] = Field(default_factory=list, description="Phrases; preferred over phrases_text when both are sent")
    phrases_text: str = Field("", max_length=8192, description="Comma/newline-separated phrases; used when phrases is empty")


class HotwordSetUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=64)
    phrases: list[str] | None = None


@app.get("/api/v1/hotwords", response_model=None)
async def list_hotword_sets():
    """List saved hotword sets with their derived per-model format tables."""
    return hotword_store.list_sets()


@app.post("/api/v1/hotwords", status_code=201)
async def create_hotword_set(payload: HotwordSetCreate):
    phrases = payload.phrases if payload.phrases else parse_hotwords(payload.phrases_text)
    try:
        return hotword_store.create(payload.name, phrases)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/v1/hotwords/import", status_code=201)
async def import_hotword_set(
    name: str = Form(..., description="Display name of the hotword set"),
    file: UploadFile = File(..., description="UTF-8 hotword table, one phrase per line"),
):
    data = await file.read(MAX_HOTWORDS_FILE_BYTES + 1)
    try:
        phrases = parse_hotwords("", data)
        return hotword_store.create(name, phrases)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/v1/hotwords/{set_id}")
async def get_hotword_set(set_id: str):
    item = hotword_store.get(set_id)
    if item is None:
        raise HTTPException(status_code=404, detail="hotword set not found")
    return hotword_store.describe(item)


@app.patch("/api/v1/hotwords/{set_id}")
async def update_hotword_set(set_id: str, payload: HotwordSetUpdate):
    try:
        item = hotword_store.update(set_id, payload.name, payload.phrases)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if item is None:
        raise HTTPException(status_code=404, detail="hotword set not found")
    return item


@app.delete("/api/v1/hotwords/{set_id}")
async def delete_hotword_set(set_id: str):
    if not hotword_store.delete(set_id):
        raise HTTPException(status_code=404, detail="hotword set not found")
    return {"status": "deleted", "id": set_id}


@app.get("/api/v1/hotwords/{set_id}/export")
async def export_hotword_set(set_id: str, format: str = Query("text", description="text, qwen3, or zipformer")):
    item = hotword_store.get(set_id)
    if item is None:
        raise HTTPException(status_code=404, detail="hotword set not found")
    if format not in HOTWORD_SET_FORMATS:
        raise HTTPException(status_code=422, detail=f"format must be one of {list(HOTWORD_SET_FORMATS)}")
    body = render_hotword_format(item["phrases"], format)
    return PlainTextResponse(
        body,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{set_id}-{format}.txt"'},
    )


@app.get("/v1/models")
async def openai_models():
    return {
        "object": "list",
        "data": (await discovery())["models"],
    }


def _asr_model_key(model: str) -> str:
    """MOSS 的裸目录 ID 与带 audiocpp- 前缀的兼容 key 指向同一 ASR 模型；其余模型原样返回。"""
    return MOSS_MODEL_KEY if model == "moss-transcribe-diarize-q8" else model


async def _transcription(
    file: UploadFile,
    model: str,
    language: str,
    response_format: str,
    task: str,
    hotwords: str = "",
    hotwords_file: UploadFile | None = None,
    hotwords_score: float | None = None,
    hotwords_set: list[str] | None = None,
    timestamp_granularities: list[str] | None = None,
    speaker_model: str = "",
    speaker_threshold: float | None = None,
):
    if file.size is not None and file.size > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail="audio file is too large")
    is_moss = False
    try:
        item = find_model(_asr_model_key(model), "asr")
        is_moss = item.get("family") == "moss_transcribe_diarize"
        if is_moss and speaker_model:
            raise HTTPException(422, "MOSS diarization cannot be combined with speaker_model")
        if is_moss and task != "transcribe":
            raise HTTPException(422, "MOSS diarization supports transcription only, not translation")
        response_format = response_format.strip().lower() if isinstance(response_format, str) else ""
        if response_format not in {"json", "verbose_json", "text", "srt", "vtt"}:
            raise HTTPException(422, f"unsupported response_format: {response_format}")
        limits = model_limits(model)
        maximum_bytes = min(settings.max_upload_mb * 1024 * 1024, int(limits["input_bytes"])) if limits else settings.max_upload_mb * 1024 * 1024
        if is_moss and not limits:
            maximum_bytes = min(maximum_bytes, MOSS_MAX_INPUT_BYTES)
        data = await file.read(maximum_bytes + 1)
        if len(data) > maximum_bytes:
            raise HTTPException(status_code=413, detail="audio file is too large")
        hotword_config = item.get("hotwords") or {}
        set_phrases: list[str] = []
        applied_sets: list[dict] = []
        for set_id in hotwords_set or []:
            saved = hotword_store.get(set_id)
            if saved is None:
                raise ValueError(f"unknown hotwords_set: {set_id}")
            set_phrases.extend(saved["phrases"])
            applied_sets.append({"id": saved["id"], "name": saved["name"]})
        hotwords_requested = bool(
            hotwords.strip() or hotwords_file is not None or hotwords_score is not None or applied_sets
        )
        hotwords_file_data = None
        if hotwords_file is not None and hotword_config.get("supported"):
            hotwords_file_data = await hotwords_file.read(MAX_HOTWORDS_FILE_BYTES + 1)
        if hotword_config.get("supported"):
            phrases = merge_phrases(set_phrases, parse_hotwords(hotwords, hotwords_file_data))
        else:
            phrases = []
        effective_score = hotwords_score if hotword_config.get("score") else None
        if effective_score is not None and not 0.0 <= effective_score <= 10.0:
            raise ValueError("hotwords_score must be between 0 and 10")
        invalid_granularities = set(timestamp_granularities or []) - {"word", "segment"}
        if invalid_granularities:
            raise ValueError(f"unsupported timestamp granularity: {sorted(invalid_granularities)}")
        if limits:
            if hotwords_requested or speaker_model or task != "transcribe":
                raise HTTPException(422, "Combined or modified ASR is not calibrated")
            samples, rate = await run_blocking(decode_calibrated_audio, data, file.filename or "audio", limits)
        else:
            if is_moss:
                samples, rate = await run_blocking(
                    decode_audio, data, file.filename or "audio",
                    max_seconds=MOSS_MAX_DURATION_SECONDS,
                )
            else:
                samples, rate = await run_blocking(decode_audio, data, file.filename or "audio")
        if not len(samples):
            raise ValueError("audio has no decodable samples")
        if limits:
            validate_inputs(
                admission_key(model),
                duration_seconds=len(samples) / rate if rate else float("nan"),
                sample_rate=rate,
                hotwords_characters=sum(len(phrase) for phrase in phrases),
            )
        if is_moss:
            from .catalog import model_files_ready, worker_files
            if worker_files.get() is None:
                ready, reason = await asyncio.to_thread(model_files_ready, item)
                if not ready:
                    raise FileNotFoundError(f"MOSS model or aligner unavailable. Verify or download it in model settings first: {reason}")
        await admit_model(admission_key(model))
        result = await run_blocking(
            transcribe, item["key"], samples, rate, language, task, phrases, effective_score
        )
        result["hotwords"] = {
            "requested": hotwords_requested,
            "supported": bool(hotword_config.get("supported")),
            "applied": bool(phrases),
            "sets": applied_sets,
            "score_applied": effective_score if phrases else None,
            "ignored": hotwords_requested and not phrases,
        }
        attribution = _speaker_block(samples, rate, speaker_model, speaker_threshold)
        if attribution is not None:
            result["speaker"] = attribution
    except KeyError:
        raise HTTPException(status_code=404, detail="ASR model not found") from None
    except FileNotFoundError as exc:
        raise HTTPException(status_code=409, detail=f"model is not ready: {exc}") from exc
    except StreamingAudioLimitExceeded as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except subprocess.CalledProcessError as exc:
        if is_moss:
            raise HTTPException(status_code=415, detail="unsupported or undecodable audio") from exc
        raise HTTPException(status_code=422, detail="audio decoding failed") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"transcription failed: {exc}") from exc
    if response_format == "text":
        return PlainTextResponse(result["text"])
    if response_format in {"srt", "vtt"}:
        return PlainTextResponse(subtitle(result, response_format),
                                 media_type="text/vtt" if response_format == "vtt" else "text/plain")
    if response_format == "json":
        return {"text": result["text"]}
    return JSONResponse(result)


@dataclasses.dataclass
class FullTranscriptionRun:
    """一次全文件请求的计划、已完成段落和结果身份。"""

    language: str
    limits: dict | None = None
    decoded: object | None = None
    parts_total: int = 0
    results: list[tuple[SpeechPart, dict]] = dataclasses.field(default_factory=list)


_FULL_FILE_PATH = "/v1/audio/transcriptions/full"
_GATEWAY_ADMISSION_HEADERS = {
    "x-vscheduler-permit-id",
    "x-vscheduler-execution-token",
    "x-vscheduler-executor-id",
}
_SEGMENT_ADMISSION_HEADERS = {
    *_GATEWAY_ADMISSION_HEADERS,
    "authorization",
    "x-vscheduler-priority",
    "x-vscheduler-preemptible",
    "x-vscheduler-allow-preemption",
    "x-vscheduler-force-admission",
    "x-vscheduler-queue-wait-seconds",
}


def _full_segment_headers(request: Request) -> dict[str, str]:
    """拒绝复用网关单次许可，只把直连调度意图传给每一段。"""
    inherited = sorted(
        header for header in _GATEWAY_ADMISSION_HEADERS if header in request.headers
    )
    if inherited:
        raise FullTranscriptionError(
            409,
            "direct_admission_required",
            "full-file transcription requires direct V-Scheduler admission; "
            "use the per-segment endpoint behind V-Router",
        )
    headers = {
        name: request.headers[name]
        for name in _SEGMENT_ADMISSION_HEADERS
        if name in request.headers and name not in _GATEWAY_ADMISSION_HEADERS
    }
    if headers.get("x-vscheduler-force-admission") != "true":
        headers.pop("authorization", None)
    return headers


@contextlib.asynccontextmanager
async def _segment_execution(headers: dict[str, str]):
    """每段使用独立许可，避免把多次模型计算记在一次预约下。"""
    execution = Execution(headers)
    token = admission_current.set(execution)
    try:
        yield execution
    finally:
        admission_current.reset(token)
        await asyncio.shield(asyncio.to_thread(execution.end))


async def _watch_disconnect(request: Request, cancel: asyncio.Event) -> None:
    """客户端断开后停止后续解码和段落，已开始的原生调用留给停止核验。"""
    try:
        while not cancel.is_set():
            if await request.is_disconnected():
                cancel.set()
                return
            await asyncio.sleep(0.5)
    except asyncio.CancelledError:
        pass


def _full_http_error(exc: HTTPException, part_number: int | None = None) -> FullTranscriptionError:
    status = exc.status_code
    codes = {
        403: "admission_denied",
        404: "model_not_found",
        409: "model_not_ready",
        413: "audio_file_too_large",
        422: "invalid_input",
        429: "service_busy",
        503: "scheduler_unavailable",
        504: "transcription_timeout",
    }
    detail = str(exc.detail or "request failed")
    if part_number is not None:
        detail = f"part {part_number}: {detail}"
    retry_after = None
    if exc.headers:
        try:
            retry_after = max(0, int(exc.headers.get("Retry-After", "")))
        except (TypeError, ValueError):
            retry_after = None
    return FullTranscriptionError(
        status,
        codes.get(status, "transcription_failed"),
        detail,
        retryable=status in {429, 503, 504},
        retry_after=retry_after,
        part_number=part_number,
    )


def _clean_results(run: FullTranscriptionRun) -> tuple[list[dict], list[float]]:
    results = []
    offsets = []
    for part, result in run.results:
        cleaned = dict(result)
        cleaned["text"] = str(cleaned.get("text") or "").strip()
        results.append(cleaned)
        offsets.append(part.start)
    return results, offsets


def _part_rows(run: FullTranscriptionRun) -> list[dict]:
    return [
        {
            "index": part.index,
            "start": round(part.start, 3),
            "end": round(part.end, 3),
            "duration": round(part.duration, 3),
            "text": result["text"],
        }
        for part, result in run.results
    ]


def _merged_full_result(run: FullTranscriptionRun) -> dict:
    if run.decoded is None:
        raise RuntimeError("decoded audio is unavailable")
    results, offsets = _clean_results(run)
    if not results:
        return {
            "text": "",
            "tokens": [],
            "timestamps": [],
            "words": [],
            "segments": [],
            "duration": round(run.decoded.duration, 3),
        }
    from .transcript import merge_segment_transcripts

    return merge_segment_transcripts(results, offsets, run.decoded.duration)


def _partial_payload(run: FullTranscriptionRun) -> dict | None:
    if run.decoded is None or not run.results:
        return None
    merged = _merged_full_result(run)
    payload = {
        "complete": False,
        "text": merged.get("text", ""),
        "duration": round(run.decoded.duration, 3),
        "parts_completed": len(run.results),
        "parts_total": run.parts_total,
        "parts": _part_rows(run),
    }
    if any(seg.get("speaker") for seg in merged.get("segments") or []):
        payload["segments"] = merged.get("segments") or []
    return payload


def _full_error_response(
    error: FullTranscriptionError,
    run: FullTranscriptionRun,
    part_number: int | None = None,
) -> JSONResponse:
    headers = {
        "Cache-Control": "no-store",
        "X-VVoice-Transcription-Complete": "false",
    }
    if error.retry_after is not None:
        headers["Retry-After"] = str(error.retry_after)
    body = {
        "detail": error.detail,
        "complete": False,
        "error": {
            "code": error.code,
            "message": error.detail,
            "status": error.status_code,
            "part_number": part_number,
            "parts_total": run.parts_total or None,
            "retryable": error.retryable,
        },
    }
    partial = _partial_payload(run)
    if partial is not None:
        body["partial"] = partial
    return JSONResponse(status_code=error.status_code, content=body, headers=headers)


def _full_success(
    run: FullTranscriptionRun,
    model: str,
    item: dict,
    response_format: str,
):
    if run.decoded is None or run.limits is None:
        raise RuntimeError("full transcription result is incomplete")
    merged = _merged_full_result(run)
    cache = cache_identity(
        model, item, run.limits, run.decoded.source_sha256, run.language
    )
    base = {
        "text": merged.get("text", ""),
        "complete": True,
        "model": model,
        "task": "transcribe",
        "duration": round(run.decoded.duration, 3),
        "parts_total": len(run.results),
        "speech_detected": bool(merged.get("text")),
        "audio": {
            "source_sample_rate": run.decoded.source_sample_rate,
            "source_channels": run.decoded.source_channels,
            "decoded_sample_rate": 16000,
        },
        "cache": cache,
    }
    headers = {
        "Cache-Control": "no-store",
        "X-VVoice-Transcription-Complete": "true",
        "X-VVoice-Cache-Key": cache["key"],
        "X-VVoice-Processing-Version": cache["processing_version"],
    }
    if response_format == "text":
        return PlainTextResponse(base["text"], headers=headers)
    verbose = {**merged, **base, "parts": _part_rows(run)}
    if response_format in {"srt", "vtt"}:
        return PlainTextResponse(
            subtitle(verbose, response_format),
            media_type="text/vtt" if response_format == "vtt" else "text/plain",
            headers=headers,
        )
    if response_format == "verbose_json":
        return JSONResponse(verbose, headers=headers)
    return JSONResponse(
        {key: base[key] for key in (
            "text",
            "complete",
            "model",
            "task",
            "duration",
            "parts_total",
            "speech_detected",
            "audio",
            "cache",
        )},
        headers=headers,
    )


FULL_TRANSCRIPTION_RESPONSES = {
    404: {"description": "ASR model key does not exist or is not an ASR model"},
    409: {"description": "Model is not ready or gateway admission cannot be split per segment"},
    413: {"description": "Encoded audio, decoded duration, or part count exceeds the configured limit"},
    415: {"description": "Unsupported, invalid, or undecodable audio"},
    422: {"description": "Invalid field or an unapproved model input metric"},
    429: {
        "description": "Scheduler resources are busy; completed parts are returned as explicit partial data"
    },
    503: {
        "description": "Scheduler admission, model calibration, or the server media decoder is unavailable"
    },
    504: {"description": "Audio decoding or the total transcription deadline expired"},
    500: {
        "description": "Model inference or result assembly failed; no successful complete result is returned"
    },
}


@app.exception_handler(StarletteHTTPException)
async def full_http_exception(request: Request, exc: StarletteHTTPException):
    """保证请求体中间件等路由外错误也遵守完整文件错误契约。"""
    if request.url.path != _FULL_FILE_PATH:
        return await http_exception_handler(request, exc)
    mapped = _full_http_error(exc)
    return _full_error_response(mapped, FullTranscriptionRun(language=""))


@app.exception_handler(RequestValidationError)
async def full_validation_exception(request: Request, exc: RequestValidationError):
    """把 multipart/字段校验失败转换为同一结构，避免伪成功或裸 422。"""
    if request.url.path != _FULL_FILE_PATH:
        return await request_validation_exception_handler(request, exc)
    error = FullTranscriptionError(
        422,
        "invalid_request",
        "full-file transcription request validation failed",
    )
    response = _full_error_response(error, FullTranscriptionRun(language=""))
    payload = json.loads(response.body)
    payload["error"]["details"] = jsonable_encoder(exc.errors())
    headers = {
        name: value
        for name, value in response.headers.items()
        if name.lower() != "content-length"
    }
    return JSONResponse(status_code=422, content=payload, headers=headers)


@app.post(
    _FULL_FILE_PATH,
    responses=FULL_TRANSCRIPTION_RESPONSES,
    summary="Transcribe one complete audio file",
)
async def full_transcriptions(
    request: Request,
    file: UploadFile = File(..., description="Complete audio file in any decoder-supported format"),
    model: str = Form(..., description="Ready and calibrated ASR model key"),
    language: str = Form("", description="Language code; empty lets the model decide"),
    response_format: str = Form("json", description="json, verbose_json, text, srt, or vtt"),
):
    """服务端完成解码、声道转换、VAD 分段和逐段准入，返回一个完整结果。

    该端点不接受热词、声纹或翻译扩展，也不复用 V-Router 的单次许可。
    每段都通过原有校准检查并独立取得、确认释放一次调度许可。
    """
    run = FullTranscriptionRun(language=language)
    try:
        form = await request.form()
        unsupported_fields = [
            name for name in ("speaker_model", "hotwords", "hotwords_file", "hotwords_score", "hotwords_set", "timestamp_granularities")
            if form.get(name) not in (None, "")
        ]
        if form.get("timestamp_granularities[]") not in (None, "") or "timestamp_granularities[]" in form:
            unsupported_fields.append("timestamp_granularities[]")
        if unsupported_fields:
            raise FullTranscriptionError(
                422,
                "invalid_request",
                "full transcription does not accept: " + ", ".join(sorted(set(unsupported_fields))),
            )
        if response_format not in RESPONSE_FORMATS:
            raise FullTranscriptionError(
                422,
                "invalid_response_format",
                f"response_format must be one of {sorted(RESPONSE_FORMATS)}",
            )
        content_length = request.headers.get("content-length", "")
        if content_length.isdecimal() and int(content_length) > settings.max_upload_mb * 1024 * 1024 + 65536:
            raise FullTranscriptionError(413, "audio_file_too_large", "audio file is too large")
        headers = _full_segment_headers(request)
        try:
            item = find_model(_asr_model_key(model), "asr")
            run.limits = model_limits(model)
        except KeyError:
            raise HTTPException(status_code=404, detail="ASR model not found") from None
        policy = segment_policy(run.limits)
        if item.get("family") == "moss_transcribe_diarize":
            from .catalog import model_files_ready, worker_files
            if worker_files.get() is None:
                ready, reason = await asyncio.to_thread(model_files_ready, item)
                if not ready:
                    raise FullTranscriptionError(
                        409,
                        "model_not_ready",
                        f"MOSS model or aligner is not ready; verify or download it in model settings first: {reason}",
                    )

        cancel = asyncio.Event()
        watcher = asyncio.create_task(_watch_disconnect(request, cancel))

        async def process():
            with tempfile.TemporaryDirectory(prefix="vvoice-full-") as directory:
                run.decoded = await decode_upload(file, Path(directory), cancel)
                if item.get("family") == "moss_transcribe_diarize":
                    parts = await asyncio.to_thread(split_parts, run.decoded.samples, policy, diarize=True)
                else:
                    parts = await asyncio.to_thread(split_parts, run.decoded.samples, policy)
                run.parts_total = len(parts)
                for part in parts:
                    if cancel.is_set():
                        raise asyncio.CancelledError
                    if part.wav_bytes > int(run.limits["input_bytes"]):
                        raise FullTranscriptionError(
                            503,
                            "invalid_model_calibration",
                            f"part {part.index + 1}: planned audio part exceeds calibrated input bytes",
                            part_number=part.index + 1,
                        )
                    try:
                        async with _segment_execution(headers) as execution:
                            validate_inputs(
                                admission_key(model),
                                duration_seconds=part.duration,
                                sample_rate=16000,
                                hotwords_characters=0,
                            )
                            await admit_model(admission_key(model))
                            result = await run_blocking(
                                transcribe,
                                item["key"],
                                part.samples,
                                16000,
                                language,
                                "transcribe",
                                [],
                                None,
                            )
                        if execution.failed:
                            raise FullTranscriptionError(
                                503,
                                "scheduler_stopped",
                                f"part {part.index + 1}: compute lease requested a stop",
                                retryable=True,
                                part_number=part.index + 1,
                            )
                    except FullTranscriptionError:
                        raise
                    except HTTPException as exc:
                        raise _full_http_error(exc, part.index + 1) from None
                    except FileNotFoundError as exc:
                        raise FullTranscriptionError(
                            409,
                            "model_not_ready",
                            f"part {part.index + 1}: model is not ready: {exc}",
                            part_number=part.index + 1,
                        ) from None
                    except ValueError as exc:
                        raise FullTranscriptionError(
                            422,
                            "invalid_input",
                            f"part {part.index + 1}: {exc}",
                            part_number=part.index + 1,
                        ) from None
                    except Exception as exc:
                        raise FullTranscriptionError(
                            500,
                            "transcription_failed",
                            f"part {part.index + 1}: {exc}",
                            retryable=True,
                            part_number=part.index + 1,
                        ) from None
                    cleaned = dict(result)
                    cleaned["text"] = str(cleaned.get("text") or "").strip()
                    run.results.append((part, cleaned))
                    if cancel.is_set():
                        raise asyncio.CancelledError

        try:
            await asyncio.wait_for(
                process(), timeout=settings.full_transcription_timeout_seconds
            )
        except asyncio.TimeoutError:
            raise FullTranscriptionError(
                504,
                "transcription_timeout",
                f"full-file transcription exceeded {settings.full_transcription_timeout_seconds} seconds",
                retryable=True,
            ) from None
        except asyncio.CancelledError:
            raise
        finally:
            cancel.set()
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)
        return _full_success(run, model, item, response_format)
    except FullTranscriptionError as exc:
        return _full_error_response(exc, run, exc.part_number)
    except HTTPException as exc:
        mapped = _full_http_error(exc)
        return _full_error_response(mapped, run, mapped.part_number)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        return _full_error_response(
            FullTranscriptionError(
                500,
                "transcription_failed",
                f"full-file transcription failed: {exc}",
            ),
            run,
        )


ASR_RESPONSES = {
    404: {"description": "ASR model key does not exist or is not an ASR model"},
    409: {"description": "Model exists but its files are not ready"},
    413: {"description": "Audio upload is larger than the configured limit"},
    422: {"description": "Invalid field, hotword file, hotword limit, score, or model capability"},
    500: {"description": "Audio decoding or inference failed"},
}


@app.post("/v1/audio/transcriptions", responses=ASR_RESPONSES)
async def transcriptions(
    file: UploadFile = File(..., description="Audio file to recognize"),
    model: str = Form(..., description="Ready ASR model key from /api/v1/discovery"),
    language: str = Form("", description="Language code; empty lets the model decide"),
    response_format: str = Form("json", description="json, verbose_json, text, srt, or vtt"),
    hotwords: str = Form("", description="Comma/newline-separated phrases; SeACo, Qwen3-ASR or Zipformer"),
    hotwords_file: UploadFile | None = File(None, description="UTF-8 text, one phrase per line"),
    hotwords_score: float | None = Form(
        None, description="Zipformer contextual-bias score from 0 to 10; ignored by other models"
    ),
    hotwords_set: list[str] | None = Form(
        None,
        description="Repeatable saved hotword set id from /api/v1/hotwords; merged with hotwords and hotwords_file",
    ),
    timestamp_granularities: list[str] | None = Form(
        None,
        alias="timestamp_granularities[]",
        description="Repeat with word and/or segment; verbose_json includes every available timestamp granularity",
    ),
    speaker_model: str = Form(
        "", description="Optional ready speaker model key; adds a speaker attribution block to verbose_json"
    ),
    speaker_threshold: float | None = Form(
        None, ge=0.0, le=1.0, description="Cosine similarity threshold for the speaker block; default 0.6"
    ),
):
    return await _transcription(
        file, model, language, response_format, "transcribe", hotwords, hotwords_file, hotwords_score,
        hotwords_set, timestamp_granularities, speaker_model, speaker_threshold,
    )


@app.post("/v1/audio/translations", responses=ASR_RESPONSES)
async def translations(
    file: UploadFile = File(..., description="Audio file to translate"),
    model: str = Form(..., description="Ready ASR model key from /api/v1/discovery"),
    language: str = Form("", description="Input language code; empty lets the model decide"),
    response_format: str = Form("json", description="json, verbose_json, text, srt, or vtt"),
    hotwords: str = Form("", description="Comma/newline-separated phrases; SeACo, Qwen3-ASR or Zipformer"),
    hotwords_file: UploadFile | None = File(None, description="UTF-8 text, one phrase per line"),
    hotwords_score: float | None = Form(
        None, description="Zipformer contextual-bias score from 0 to 10; ignored by other models"
    ),
    hotwords_set: list[str] | None = Form(
        None,
        description="Repeatable saved hotword set id from /api/v1/hotwords; merged with hotwords and hotwords_file",
    ),
    timestamp_granularities: list[str] | None = Form(
        None,
        alias="timestamp_granularities[]",
        description="Repeat with word and/or segment; verbose_json includes every available timestamp granularity",
    ),
    speaker_model: str = Form(
        "", description="Optional ready speaker model key; adds a speaker attribution block to verbose_json"
    ),
    speaker_threshold: float | None = Form(
        None, ge=0.0, le=1.0, description="Cosine similarity threshold for the speaker block; default 0.6"
    ),
):
    return await _transcription(
        file, model, language, response_format, "translate", hotwords, hotwords_file, hotwords_score,
        hotwords_set, timestamp_granularities, speaker_model, speaker_threshold,
    )


async def _streaming_hotwords(model: str, hotwords: str, hotwords_set: list[str] | None, hotwords_score: float | None):
    """Validate a streaming model and merge its hotword inputs."""
    item = find_model(model, "asr")
    if not item.get("streaming"):
        raise HTTPException(status_code=422, detail=f"model {model} does not support streaming recognition")
    hotword_config = item.get("hotwords") or {}
    set_phrases: list[str] = []
    applied_sets: list[dict] = []
    for set_id in hotwords_set or []:
        saved = hotword_store.get(set_id)
        if saved is None:
            raise HTTPException(status_code=422, detail=f"unknown hotwords_set: {set_id}")
        set_phrases.extend(saved["phrases"])
        applied_sets.append({"id": saved["id"], "name": saved["name"]})
    phrases = merge_phrases(set_phrases, parse_hotwords(hotwords)) if hotword_config.get("supported") else []
    effective_score = hotwords_score if hotword_config.get("score") else None
    if effective_score is not None and not 0.0 <= effective_score <= 10.0:
        raise HTTPException(status_code=422, detail="hotwords_score must be between 0 and 10")
    return item, phrases, effective_score, applied_sets


@contextlib.asynccontextmanager
async def _online_request(model: str, phrases: list[str], score: float | None):
    if settings.profile == "l4t" and os.getenv("VVOICE_SCHEDULER_REQUIRED") == "true":
        async with registry.subprocess_inference(model), streaming_worker(model, phrases, score) as worker:
            yield worker.feed, worker.finish
        return

    with online_session(model, phrases, score) as (recognizer, stream):
        async def feed(samples: np.ndarray, rate: int, partials: bool = False):
            return await run_blocking(feed_online_chunk, recognizer, stream, samples, rate, partials)

        async def finish():
            return await run_blocking(finish_online_stream, recognizer, stream)

        yield feed, finish


@app.post("/v1/audio/streaming/transcriptions", responses={
    **ASR_RESPONSES,
    413: {"description": "Streaming audio exceeds the configured total byte or decoded duration limit"},
})
async def streaming_transcriptions(
    request: Request,
    model: str = Query(..., description="Ready streaming ASR model key from /api/v1/discovery"),
    language: str = Query("", description="Kept for contract symmetry; streaming models auto-detect"),
    format: str = Query("pcm", description="pcm (raw s16le mono), wav (uncompressed mono RIFF), or auto (buffered, decoded at end)"),
    sample_rate: int = Query(16000, gt=0, le=192000, description="Sample rate for format=pcm; wav uses its header"),
    response_format: str = Query("verbose_json", description="verbose_json, json, or text"),
    hotwords: str = Query("", description="One-shot comma/newline-separated phrases for hotword-capable streaming models"),
    hotwords_set: list[str] | None = Query(None, description="Repeatable saved hotword set id from /api/v1/hotwords"),
    hotwords_score: float | None = Query(None, description="Contextual-bias score from 0 to 10; streaming Zipformer only"),
    speaker_model: str = Query("", description="Optional ready speaker model key; adds a speaker attribution block to the final response"),
    speaker_threshold: float | None = Query(None, ge=0.0, le=1.0, description="Cosine similarity threshold for the speaker block; default 0.6"),
):
    """Realtime streaming transcription over a chunked HTTP request body.

    The body is audio transmitted incrementally; V-Voice feeds every chunk into
    the OnlineRecognizer as it arrives and returns the final transcript when the
    body ends. Use ``format=pcm`` or ``wav`` for true incremental decoding;
    ``auto`` buffers the whole body and decodes once. Total bytes and decoded
    duration are limited per request. Limits default to 200 MiB and 1,800 seconds.
    """
    try:
        item, phrases, effective_score, applied_sets = await _streaming_hotwords(
            model, hotwords, hotwords_set, hotwords_score
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="ASR model not found") from None
    except FileNotFoundError as exc:
        raise HTTPException(status_code=409, detail=f"model is not ready: {exc}") from exc

    if format not in {"pcm", "wav", "auto"}:
        raise HTTPException(status_code=422, detail="format must be pcm, wav, or auto")
    decoder = StreamingPcmDecoder(
        format, sample_rate, max_bytes=settings.max_upload_mb * 1024 * 1024,
        max_seconds=settings.streaming_max_seconds,
    )
    speaker_chunks: list[np.ndarray] | None = [] if speaker_model else None
    try:
        async with _online_request(model, phrases, effective_score) as (feed, finish):
            async for chunk in request.stream():
                for samples in decoder.feed(chunk):
                    if speaker_chunks is not None:
                        speaker_chunks.append(samples)
                    await feed(samples, decoder.rate or sample_rate)
            tail = await run_blocking(decoder.flush)
            if tail is not None:
                samples, tail_rate = tail
                if len(samples):
                    if speaker_chunks is not None:
                        speaker_chunks.append(samples)
                    await feed(samples, tail_rate or sample_rate)
            raw = await finish()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=409, detail=f"model is not ready: {exc}") from exc
    except StreamingAudioLimitExceeded as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(status_code=500, detail=f"streaming transcription failed: {exc}") from exc

    result = normalize_transcript(raw, decoder.duration)
    result["streaming"] = True
    result["hotwords"] = {
        "requested": bool(phrases or applied_sets or hotwords_score is not None),
        "supported": bool((item.get("hotwords") or {}).get("supported")),
        "applied": bool(phrases),
        "sets": applied_sets,
        "score_applied": effective_score if phrases else None,
        "ignored": not phrases and bool(hotwords or applied_sets),
    }
    if speaker_chunks:
        result["speaker"] = await run_blocking(
            _streaming_speaker, speaker_chunks, decoder.rate or sample_rate, speaker_model, speaker_threshold,
        )
    if response_format == "text":
        return PlainTextResponse(result["text"])
    if response_format == "json":
        return {"text": result["text"]}
    return JSONResponse(result)


@app.websocket("/v1/audio/streaming/ws")
async def streaming_ws(
    websocket: WebSocket,
    model: str = Query(..., description="Ready streaming ASR model key"),
    format: str = Query("pcm", description="pcm (raw s16le mono) or wav; partial results require endpoint-enabled models"),
    sample_rate: int = Query(16000, gt=0, le=192000),
    hotwords: str = Query(""),
    hotwords_set: list[str] | None = Query(None),
    hotwords_score: float | None = Query(None),
    speaker_model: str = Query("", description="Optional speaker model key; the final message gains a speaker attribution block"),
    speaker_threshold: float | None = Query(None, ge=0.0, le=1.0),
):
    """Realtime streaming ASR over WebSocket.

    Protocol: send binary audio frames (raw s16le mono PCM unless format=wav),
    receive JSON ``{"type": "partial", "text": ..., "is_endpoint": ...}`` while
    streaming; send the text frame ``{"type": "finish"}`` (or close) to receive
    ``{"type": "final", "text": ..., "duration": ...}``. Errors close the socket
    with code 4404/4409/4413/4422/4500 and a JSON ``{"type": "error", "detail": ...}``.
    Close code 4413 means the session exceeded its byte or decoded duration limit.
    """
    await websocket.accept()
    try:
        try:
            item, phrases, effective_score, _ = await _streaming_hotwords(model, hotwords, hotwords_set, hotwords_score)
            if speaker_model:
                find_model(speaker_model, "speaker")
        except KeyError:
            await websocket.send_json({"type": "error", "detail": f"model not found: {speaker_model or model}"})
            await websocket.close(code=4404)
            return
        except HTTPException as exc:
            await websocket.send_json({"type": "error", "detail": exc.detail})
            await websocket.close(code=4400 + (exc.status_code % 100))
            return
        if format not in {"pcm", "wav"}:
            await websocket.send_json({"type": "error", "detail": "format must be pcm or wav"})
            await websocket.close(code=4422)
            return
        decoder = StreamingPcmDecoder(
            format, sample_rate, max_bytes=settings.max_upload_mb * 1024 * 1024,
            max_seconds=settings.streaming_max_seconds,
        )
        speaker_chunks: list[np.ndarray] | None = [] if speaker_model else None
        final = None
        async with _online_request(model, phrases, effective_score) as (feed, finish):
            while True:
                message = await websocket.receive()
                if message["type"] == "websocket.disconnect":
                    break
                if message.get("bytes") is not None:
                    partial = None
                    for samples in decoder.feed(message["bytes"]):
                        if speaker_chunks is not None:
                            speaker_chunks.append(samples)
                        partial = await feed(samples, decoder.rate or sample_rate, True)
                    if partial and partial["text"]:
                        await websocket.send_json({
                            "type": "partial",
                            "text": partial["text"],
                            "is_endpoint": partial["is_endpoint"],
                        })
                    continue
                text = message.get("text")
                if text is None:
                    continue
                try:
                    control = json.loads(text)
                except json.JSONDecodeError:
                    control = {"type": text}
                if control.get("type") == "finish":
                    tail = decoder.flush()
                    if tail is not None and len(tail[0]):
                        await feed(tail[0], tail[1] or sample_rate)
                    final = {"type": "final", **(await finish())}
                    break
        if final is not None:
            if speaker_chunks:
                final["speaker"] = await run_blocking(
                    _streaming_speaker, speaker_chunks, decoder.rate or sample_rate, speaker_model, speaker_threshold,
                )
            await websocket.send_json(final)
    except WebSocketDisconnect:
        return
    except Exception as exc:
        try:
            await websocket.send_json({"type": "error", "detail": str(exc)})
            await websocket.close(code=4413 if isinstance(exc, StreamingAudioLimitExceeded) else 4500)
        except Exception:
            pass
        return
    try:
        await websocket.close()
    except Exception:
        pass


async def _decode_upload(file: UploadFile, filename: str = "audio") -> tuple:
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail="audio file is too large")
    return await run_blocking(decode_audio, data, file.filename or filename)


def _streaming_speaker(chunks: list[np.ndarray], sample_rate: int, speaker_model: str, threshold: float | None):
    samples = chunks[0] if len(chunks) == 1 else np.concatenate(chunks)
    return _speaker_block(samples, sample_rate, speaker_model, threshold)


def _speaker_block(samples, sample_rate: int, speaker_model: str, threshold: float | None):
    """Attach speaker attribution to a transcription; OpenAI has no equivalent
    standard, so this is exposed as the optional speaker_model parameter."""
    if not speaker_model:
        return None
    try:
        find_model(speaker_model, "speaker")
    except KeyError:
        raise HTTPException(status_code=404, detail=f"speaker model not found: {speaker_model}") from None
    effective_threshold = DEFAULT_IDENTIFY_THRESHOLD if threshold is None else float(threshold)
    if not 0.0 <= effective_threshold <= 1.0:
        raise HTTPException(status_code=422, detail="speaker_threshold must be between 0 and 1")
    block = {"model": speaker_model, "threshold": effective_threshold, "identified": False, "speaker": None, "score": 0.0, "ranked": []}
    try:
        embedding = extract_embedding(speaker_model, samples, sample_rate)
        ranked = speaker_store.rank(embedding, limit=5)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=409, detail=f"speaker model is not ready: {exc}") from exc
    except Exception as exc:  # keep the transcription result; report attribution failure inline
        block["error"] = str(exc)
        return block
    best = ranked[0] if ranked else None
    identified = bool(best and best["score"] >= effective_threshold)
    block.update({
        "identified": identified,
        "speaker": best if identified else None,
        "score": best["score"] if best else 0.0,
        "ranked": ranked,
    })
    return block


@app.get("/api/v1/speakers")
async def managed_speakers():
    """List enrolled voiceprints (management plane)."""
    return speaker_store.list_speakers()


@app.post("/api/v1/speakers", status_code=201)
async def enroll_speaker(
    name: str = Form(..., description="Display name of the enrolled speaker"),
    file: UploadFile = File(..., description="Enrollment audio (speech from this speaker)"),
    model: str = Form("speaker-campplus-zh-en", description="Ready speaker model key"),
):
    """Enroll a speaker voiceprint from uploaded audio."""
    try:
        find_model(model, "speaker")
        await admit_model(model)
        samples, rate = await _decode_upload(file)
        embedding = await run_blocking(extract_embedding, model, samples, rate)
        return speaker_store.create(name, embedding, model)
    except KeyError:
        raise HTTPException(status_code=404, detail="speaker model not found") from None
    except FileNotFoundError as exc:
        raise HTTPException(status_code=409, detail=f"model is not ready: {exc}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(status_code=500, detail=f"speaker enrollment failed: {exc}") from exc


@app.delete("/api/v1/speakers/{speaker_id}")
async def delete_speaker(speaker_id: str):
    if not speaker_store.delete(speaker_id):
        raise HTTPException(status_code=404, detail="speaker not found")
    return {"status": "deleted", "id": speaker_id}


@app.get("/v1/audio/speakers")
async def audio_speakers(model: str = Query("speaker-campplus-zh-en", description="Ready speaker model key")):
    """Public list of enrolled voiceprints for dependent clients."""
    try:
        find_model(model, "speaker")
    except KeyError:
        raise HTTPException(status_code=404, detail="speaker model not found") from None
    speakers = speaker_store.list_speakers()
    return {"object": "list", "model": model, "default_threshold": DEFAULT_IDENTIFY_THRESHOLD, "speakers": speakers, "data": speakers}


@app.post("/v1/audio/speakers/identify")
async def speakers_identify(
    file: UploadFile = File(..., description="Audio to attribute to an enrolled speaker"),
    model: str = Form("speaker-campplus-zh-en", description="Ready speaker model key"),
    threshold: float = Form(DEFAULT_IDENTIFY_THRESHOLD, ge=0.0, le=1.0, description="Cosine similarity threshold"),
):
    """Identify which enrolled speaker (if any) spoke in the audio."""
    try:
        find_model(model, "speaker")
        await admit_model(model)
        samples, rate = await _decode_upload(file)
        embedding = await run_blocking(extract_embedding, model, samples, rate)
        ranked = speaker_store.rank(embedding, limit=5)
    except KeyError:
        raise HTTPException(status_code=404, detail="speaker model not found") from None
    except FileNotFoundError as exc:
        raise HTTPException(status_code=409, detail=f"model is not ready: {exc}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(status_code=500, detail=f"speaker identification failed: {exc}") from exc
    best = ranked[0] if ranked else None
    identified = bool(best and best["score"] >= threshold)
    return {
        "object": "speaker.identification",
        "model": model,
        "threshold": threshold,
        "identified": identified,
        "speaker": best if identified else None,
        "score": best["score"] if best else 0.0,
        "ranked": ranked,
    }


@app.post("/v1/audio/speakers/verify")
async def speakers_verify(
    file: UploadFile = File(..., description="Audio to verify against a speaker"),
    speaker: str = Form(..., description="Enrolled speaker id or exact name"),
    model: str = Form("speaker-campplus-zh-en", description="Ready speaker model key"),
    threshold: float = Form(DEFAULT_IDENTIFY_THRESHOLD, ge=0.0, le=1.0, description="Cosine similarity threshold"),
):
    """Verify the audio against one enrolled speaker voiceprint."""
    enrolled = speaker_store.find(speaker)
    if enrolled is None:
        raise HTTPException(status_code=404, detail="speaker not found")
    try:
        find_model(model, "speaker")
        await admit_model(model)
        samples, rate = await _decode_upload(file)
        embedding = await run_blocking(extract_embedding, model, samples, rate)
        ranked = speaker_store.rank(embedding)
        match = next((row for row in ranked if row["id"] == enrolled["id"]), None)
        score = match["score"] if match else 0.0
    except KeyError:
        raise HTTPException(status_code=404, detail="speaker model not found") from None
    except FileNotFoundError as exc:
        raise HTTPException(status_code=409, detail=f"model is not ready: {exc}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(status_code=500, detail=f"speaker verification failed: {exc}") from exc
    return {
        "object": "speaker.verification",
        "model": model,
        "speaker": SpeakerStore.describe(enrolled),
        "threshold": threshold,
        "score": score,
        "verified": bool(score >= threshold),
    }


@app.post("/transcribe")
async def legacy_transcribe(
    audio: bytes = Body(..., media_type="application/octet-stream"),
    model: str = Query("sensevoice-int8"),
    lang: str = Query(""),
):
    try:
        item = find_model(_asr_model_key(model), "asr")
        limits = model_limits(model)
        if limits:
            samples, rate = await run_blocking(decode_calibrated_audio, audio, "audio.bin", limits)
            validate_inputs(
                admission_key(model),
                duration_seconds=len(samples) / rate if rate else float("nan"),
                sample_rate=rate,
                hotwords_characters=0,
            )
        else:
            samples, rate = await run_blocking(decode_audio, audio, "audio.bin")
        await admit_model(admission_key(model))
        result = await run_blocking(transcribe, item["key"], samples, rate, lang, "transcribe")
        return {"text": result["text"]}
    except KeyError:
        raise HTTPException(status_code=404, detail="ASR model not found") from None
    except FileNotFoundError as exc:
        raise HTTPException(status_code=409, detail=f"model is not ready: {exc}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(status_code=500, detail=f"transcription failed: {exc}") from exc


@app.post("/v1/audio/speech")
async def speech(request: SpeechRequest):
    try:
        item = find_model(request.model, "tts")
        options = {}
        if item["runtime"]["family"] == "audio_cpp":
            options = {"reference_audio": request.reference_audio, "reference_text": request.reference_text, "voice_description": request.voice_description,
                       "emotion_text": request.emotion_text, "emotion_strength": request.emotion_strength}
        samples, rate = await run_blocking(
            synthesize, request.model, request.input, request.voice, request.speed, request.language, **options
        )
        body, media_type = await run_blocking(encode_audio, samples, rate, request.response_format)
        return Response(body, media_type=media_type, headers={"Content-Disposition": f'inline; filename="speech.{request.response_format}"'})
    except KeyError:
        raise HTTPException(status_code=404, detail="TTS model not found") from None
    except FileNotFoundError as exc:
        raise HTTPException(status_code=409, detail=f"model is not ready: {exc}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(status_code=500, detail=f"speech synthesis failed: {exc}") from exc


@app.get("/v1/audio/voices")
async def voices(model: str = "kokoro-multilang"):
    try:
        item = find_model(model, "tts")
    except KeyError:
        raise HTTPException(status_code=404, detail="TTS model not found") from None
    values = [{"id": key, "name": key, **value} for key, value in (item.get("voices") or {}).items()]
    return {
        "object": "list",
        "model": model,
        "default_voice": "default",
        "voices": values,
        "data": values,
    }


from .api_documentation import build_openapi as _build_openapi
from fastapi.openapi.docs import get_swagger_ui_html
app.openapi = lambda: _build_openapi(app)

@app.get("/docs", include_in_schema=False)
async def api_documentation():
    return get_swagger_ui_html(openapi_url="openapi.json", title="V-Voice VOS API")

@app.get("/api-guide", include_in_schema=False)
async def full_api_guide():
    return FileResponse(Path(__file__).with_name("api-guide.html"), media_type="text/html")


frontend = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if os.getenv("VVOICE_STUDIO_ENABLED") == "true":
    from .studio import proxy as studio_proxy

    @app.get("/api/v1/scheduler/binding", tags=["Scheduling"])
    async def scheduler_binding_status(request: Request):
        """Public redacted automatic-binding status; never returns service credentials."""
        return await studio_proxy(request, "api/v1/scheduler/binding")

    @app.post("/api/v1/scheduler/binding", tags=["Scheduling"], openapi_extra={
        "requestBody": {"required": True, "content": {"application/json": {"schema": SchedulerBindingDocument.model_json_schema()}}},
    })
    async def scheduler_binding_update(request: Request, _identity: HTTPAuthorizationCredentials | None = Security(
        HTTPBearer(auto_error=False, scheme_name="VOSApplicationBearer",
                   description="VOS context access token for com.ictrek.v-scheduler; not a user token"))):
        """VOS Scheduler application only: validate and atomically apply a versioned binding.

        The server-to-server JSON contract is documented in docs/scheduler-auto-binding.md.
        User tokens, including administrator user tokens, cannot configure this endpoint.
        """
        return await studio_proxy(request, "api/v1/scheduler/binding")

    @app.post("/studio-api/call", tags=["Private workbench"], openapi_extra={
        "requestBody": {"required": True, "content": {"application/json": {
            "schema": WorkbenchCallDocument.model_json_schema(),
        }}},
    })
    async def workbench_call(request: Request, _identity: HTTPAuthorizationCredentials | None = Security(
        HTTPBearer(auto_error=False, scheme_name="VOSUserBearer", description="Current VOS user access token; not a service token"))):
        """Private user RPC: projects, music/score generation, job polling/cancellation and voices.

        Returns result or error (check error even on HTTP 200). generation.start returns a job ID;
        poll state.get activity/history and read results only after Scheduler-confirmed success.
        Model download/cancel additionally require an administrator. The Go adapter enforces
        identity, method allowlist, payload validation, user isolation and scheduling.
        These are not OpenAI-standard music endpoints or gateway-forwarded public APIs.
        """
        return await studio_proxy(request, "studio-api/call")

    @app.post("/studio-api/video-export", tags=["Private workbench"], response_class=FileResponse,
              responses={200: {"content": {"video/mp4": {"schema": {"type": "string", "format": "binary"}}}},
                         401: {"description": "VOS sign-in required"}, 413: {"description": "Combined inputs exceed 200 MiB"},
                         422: {"description": "Invalid form or unsupported media"}, 429: {"description": "Export already in progress"},
                         503: {"description": "VOS identity service unavailable"}, 504: {"description": "Video export timed out"}})
    async def workbench_video_export(
        request: Request,
        video: UploadFile = File(description="Source MP4 video, up to one hour"),
        dub: UploadFile = File(description="Timed WAV dialogue mix"),
        captions: UploadFile | None = File(default=None, description="Optional UTF-8 SRT captions"),
        background: UploadFile | None = File(default=None, description="Optional separated background WAV, mixed at 25% gain"),
        default_track: Literal["dub", "original"] = Form(default="dub"),
        _identity: HTTPAuthorizationCredentials | None = Security(HTTPBearer(auto_error=False, scheme_name="VOSUserBearer")),
    ):
        """Mux source video, original audio, a dubbed audio track and optional subtitles."""
        from .dialogue import _verify_user
        from .video_export import export_video

        await _verify_user(request)
        return await export_video(video, dub, captions, background, default_track)

    @app.get("/studio-api/media/{kind}/{file_name}", tags=["Private workbench"], responses={
        200: {"description": "User-owned audio file", "content": {"audio/wav": {"schema": {"type": "string", "format": "binary"}}}},
        401: {"description": "VOS user authentication required"},
        404: {"description": "Missing, foreign or not-yet-approved result"},
    })
    async def workbench_media(kind: Literal["voices", "outputs"], file_name: str, request: Request,
                              _identity: HTTPAuthorizationCredentials | None = Security(
                                  HTTPBearer(auto_error=False, scheme_name="VOSUserBearer"))):
        """Download a reference voice or completed output belonging to the authenticated user.

        Obtain file_name from state.get history/voices; internal filesystem paths are not accepted.
        """
        return await studio_proxy(request, f"studio-api/media/{kind}/{file_name}")

    if frontend.is_dir():
        app.mount("/service/assets", StaticFiles(directory=frontend / "assets"), name="service-assets")

        @app.get("/service/{path:path}", include_in_schema=False)
        async def service_console(path: str):
            candidate = (frontend / path).resolve()
            if candidate.is_file() and frontend.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(frontend / "index.html", headers={"Cache-Control": "no-store"})

    @app.api_route("/{path:path}", methods=["GET", "HEAD", "POST", "PUT", "DELETE"], include_in_schema=False)
    async def studio_transport(request: Request, path: str):
        if path.startswith(("api/", "v1/")):
            raise HTTPException(404, "API endpoint not found")
        return await studio_proxy(request, path)
elif frontend.is_dir():
    app.mount("/assets", StaticFiles(directory=frontend / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path.startswith(("api/", "v1/")):
            raise HTTPException(404, "API endpoint not found")
        candidate = (frontend / path).resolve()
        if candidate.is_file() and frontend.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(frontend / "index.html")


@app.on_event("startup")
async def start_application_lifecycle():
    await dialogue_manager.recover()
    if os.getenv("VVOICE_SCHEDULER_REQUIRED") == "true":
        from .admission import lifecycle
        from .compute import start_reconciliation
        lifecycle().start()
        start_reconciliation()


@app.on_event("shutdown")
async def stop_application_lifecycle():
    await dialogue_manager.close()
    from . import admission
    if admission._lifecycle is not None:
        from .compute import stop_reconciliation
        await stop_reconciliation()
        await asyncio.to_thread(admission._lifecycle.close)
