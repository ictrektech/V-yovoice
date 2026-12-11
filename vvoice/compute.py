"""V-Voice 主实例的跨节点转写入口。"""
from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import io
import json
import logging
import re
import tempfile
import wave
from contextlib import asynccontextmanager
from pathlib import Path
from time import monotonic
from typing import Callable, Literal
from uuid import uuid4

import httpx
import numpy as np
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from .admission import configuration, model_limits
from .catalog import find_model
from .config import settings
from .dialogue import Identity, _admin, _verify_user
from .full_transcription import FullTranscriptionError, decode_upload, segment_policy, split_parts
from .modelhub import list_models
from .scheduling_options import operator_headers
from .transcript import merge_segment_transcripts
from .worker import MODE
from .worker_execution import MAX_AUDIO_BYTES, TASK_TYPE, SpeechParameters
from .worker_models import (
    EMBED, MAX_OUTPUT_BYTES, MODELS, SENSEVOICE, SYNTHESIZE, WORKBENCH, model_ids, model_spec,
    weight_files, workbench_models,
)
from .speakers import DEFAULT_IDENTIFY_THRESHOLD, SpeakerStore, open_speaker_store
from .worker_weights import CHUNK_BYTES, Manifest, write_json

router = APIRouter(prefix="/api/v1/compute")
DEPLOYMENT_ID = r"^[a-f0-9]{32}$"
ID = r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$"
WeightMode = Literal["auto", "shared", "copy"]
_preparations: dict[tuple[str, str], asyncio.Task] = {}
_mutating: set[str] = set()
_poller: asyncio.Task | None = None
_retry_after: dict[tuple[str, str], float] = {}
logger = logging.getLogger(__name__)
_shared_errors = {"BACKEND_SHARED_MODEL_HUB_UNAVAILABLE", "BACKEND_TRANSFER_CONFLICT",
                  "BACKEND_TRANSFER_NOT_FOUND"}
_REMOTE_INPUT_REJECTED = "远端节点拒绝该段音频或模型权重不可用，请缩短音频、检查目标节点限制或部署状态后重试。"
_REMOTE_AUDIO_PREP_FAILED = "音频转码或分段失败，请检查文件格式后重试。"
_REMOTE_AUDIO_TOO_LARGE = "音频文件超过上传上限，请拆分后重试。"
_REMOTE_AUDIO_TOO_LONG = "音频分段数量超过上限，请缩短音频后重试。"
_REMOTE_AUDIO_UNSUPPORTED = "无法解码音频，请转换为 WAV 或 MP3 后重试。"
_REMOTE_AUDIO_TIMEOUT = "音频转码超时，请重试。"
_REMOTE_MODEL_LIMITS_UNAVAILABLE = "目标模型缺少可用的输入限制，请先完成模型校准。"


def client() -> httpx.AsyncClient:
    config = configuration()
    return httpx.AsyncClient(base_url=config["url"].rstrip("/") + "/",
                             headers={"Authorization": "Bearer " + config["token"]},
                             timeout=25, follow_redirects=False)


async def scheduler(connection: httpx.AsyncClient, method: str, path: str, **kwargs):
    try:
        response = await connection.request(method, path, **kwargs)
        body = response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, "VOICE_COMPUTE_SCHEDULER_UNAVAILABLE") from None
    if response.is_error:
        code = body.get("code") if isinstance(body, dict) else None
        if not isinstance(code, str):
            code = "VOICE_COMPUTE_SCHEDULER_REJECTED"
        raise HTTPException(response.status_code, code)
    if not isinstance(body, dict) or body.get("code") != "OK":
        raise HTTPException(503, "VOICE_COMPUTE_SCHEDULER_UNAVAILABLE")
    return body["data"]


def worker_deployment(row: dict) -> bool:
    return row.get("app_id") == settings.app_id and row.get("config", {}).get("mode") == MODE


def remote_model_limits(model_id: str) -> dict:
    """读取目标模型可用于分段的保守校准值。"""
    limits = None
    try:
        limits = model_limits(model_id)
    except HTTPException:
        pass
    if not isinstance(limits, dict):
        try:
            _, _, limits = model_spec(model_id)
        except (KeyError, TypeError):
            raise HTTPException(503, _REMOTE_MODEL_LIMITS_UNAVAILABLE) from None
    limits = dict(limits)
    # Worker 自身声明的模型上限也必须遵守；本地绑定可能面向不同节点的校准。
    try:
        _, _, worker_limits = model_spec(model_id)
    except (KeyError, TypeError):
        worker_limits = {}
    for key in ("duration_seconds", "input_bytes", "sample_rate"):
        if key in limits and key in worker_limits:
            limits[key] = min(limits[key], worker_limits[key])
    return limits


def encode_wav_part(samples: np.ndarray) -> bytes:
    """把已解码的段编码为 16 kHz 单声道 PCM16 WAV。"""
    pcm = (np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0) * 32767).astype("<i2").tobytes()
    output = io.BytesIO()
    with wave.open(output, "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(16_000)
        stream.writeframes(pcm)
    return output.getvalue()


def _audio_preparation_error(error: FullTranscriptionError) -> HTTPException:
    if error.code in {"audio_file_too_large",}:
        return HTTPException(413, _REMOTE_AUDIO_TOO_LARGE)
    if error.code in {"too_many_audio_parts",}:
        return HTTPException(413, _REMOTE_AUDIO_TOO_LONG)
    if error.code in {"unsupported_audio", "empty_audio", "source_sample_rate_too_large",
                      "source_channels_too_large"}:
        return HTTPException(422, _REMOTE_AUDIO_UNSUPPORTED)
    if error.code == "audio_decode_timeout":
        return HTTPException(504, _REMOTE_AUDIO_TIMEOUT)
    if error.code in {"model_not_calibrated", "invalid_model_calibration"}:
        return HTTPException(503, _REMOTE_MODEL_LIMITS_UNAVAILABLE)
    return HTTPException(error.status_code, _REMOTE_AUDIO_PREP_FAILED)


def _remote_failure(code: str | None) -> HTTPException:
    if code == "BACKEND_TRANSFER_CONFLICT":
        return HTTPException(409, _REMOTE_INPUT_REJECTED)
    if code == "WORKER_INPUT_OR_WEIGHTS_INVALID":
        return HTTPException(409, _REMOTE_INPUT_REJECTED)
    return HTTPException(409, "VOICE_COMPUTE_TRANSCRIPTION_FAILED")


async def require_admin(identity: Identity = Depends(_verify_user)) -> None:
    if not _admin(identity):
        raise HTTPException(403, "VOICE_COMPUTE_ADMIN_REQUIRED")


async def node_inventory(connection: httpx.AsyncClient) -> dict[tuple[str, str], dict] | None:
    # 节点目录暂不可读时仍保留可调用的部署和节点 ID。
    try:
        inventory = await scheduler(connection, "GET", "managed-nodes")
    except HTTPException:
        return None
    return {
        (kind, row["id"]): row
        for kind, field in (("ssh", "items"), ("cluster", "cluster_nodes"))
        for row in inventory.get(field, [])
    }


def node_name(row: dict) -> str | None:
    return row.get("name") or row.get("hostname")


async def node_names(connection: httpx.AsyncClient) -> dict[tuple[str, str], str | None]:
    return {key: node_name(row) for key, row in (await node_inventory(connection) or {}).items()}


def _task_model_ids(task_type: str) -> tuple[str, ...]:
    if task_type == WORKBENCH:
        return tuple(workbench_models())
    return tuple(key for key, spec in MODELS.items() if spec[0] == task_type)


@router.get("/placements")
async def placements(task_type: Literal["voice.transcribe", "voice.synthesize", "voice.speaker_embedding", "voice.workbench"] = TASK_TYPE,
                     identity: Identity = Depends(_verify_user)):
    is_admin = _admin(identity)
    task_keys = _task_model_ids(task_type)
    async with client() as connection:
        records = await scheduler(connection, "GET", "backend-deployments")
        placements_with_targets = []
        running_nodes = []
        for row in records["items"]:
            if worker_deployment(row) and row["state"] == "running" and not row.get("last_error"):
                target = (row["target_kind"], row["target_id"])
                ready_models: list[str] = []
                try:
                    selected = await scheduler(connection, "GET", f"backend-deployments/{row['id']}/models")
                except HTTPException as error:
                    if error.status_code == 409:
                        selected = {"items": []}
                    else:
                        raise
                for item in selected["items"]:
                    if item["task_type"] == task_type:
                        placements_with_targets.append((item, target))
                        ready_models.append(item["model_id"])
                # 优先使用调度器分配的真实 node_id（如 tc35-voice-preflight），仅在节点尚无任何登记模型时回退 target_id。
                resolved_node_id = next(
                    (item["node_id"] for item in selected["items"] if item.get("node_id")),
                    row["target_id"],
                )
                # 返回所有运行中的远端算力节点，前端按需展示已就绪或待准备状态，避免节点在不同功能页“消失”。
                preparations = [
                    {
                        "model_id": record["model_id"],
                        "state": record["state"],
                        "phase": record.get("phase"),
                        "received_bytes": record.get("received_bytes", 0),
                        "total_bytes": record.get("total_bytes", 0),
                        "error": record.get("error"),
                    }
                    for key in task_keys
                    if (record := read_preparation(row["id"], key)) and record["state"] != "registered"
                ]
                running_nodes.append(({
                    "deployment_id": row["id"],
                    "node_id": resolved_node_id,
                    "profile": row.get("config", {}).get("profile") or row.get("profile") or "",
                    "ready_models": ready_models,
                    "preparations": preparations,
                    "can_prepare": is_admin,
                }, target))
        names = await node_names(connection) if (placements_with_targets or running_nodes) else {}
        return {
            "items": [{**item, "node_name": names.get(target)} for item, target in placements_with_targets],
            "nodes": [{**node, "node_name": names.get(target)} for node, target in running_nodes],
            "can_force_admission": is_admin,
        }


@router.get("/deployments", dependencies=[Depends(require_admin)])
async def deployments():
    async with client() as connection:
        access, rows, inventory = await asyncio.gather(
            scheduler(connection, "GET", f"backend-deployment-access/{settings.app_id}"),
            scheduler(connection, "GET", "backend-deployments"),
            node_inventory(connection),
        )
        nodes = None if inventory is None else [
            {"kind": kind, "id": node_id, "name": node_name(node),
             "profile": node.get("profile"), "status": node.get("status"),
             "connection_error": node.get("connection_error")
             if node.get("connection_error") in {
                 "NODE_SSH_AUTH_REJECTED", "NODE_SSH_SUDO_FAILED", "NODE_SSH_CHECK_TIMEOUT", "NODE_SSH_UNREACHABLE",
             } else None}
            for (kind, node_id), node in inventory.items() if node.get("access_mode") != "local"
        ]
        inventory = inventory or {}
        async def describe(row):
            registered = []
            if row["state"] == "running" and not row.get("last_error"):
                try:
                    result = await scheduler(connection, "GET", f"backend-deployments/{row['id']}/models")
                    registered = [item["model_id"] for item in result["items"]]
                except HTTPException as error:
                    if error.status_code != 409:
                        raise
            node = inventory.get((row["target_kind"], row["target_id"]), {})
            return {**row, "node_name": node_name(node),
                    "weight_policy": ("local" if node.get("app_model_hub_local") else "nfs"
                                      if node.get("app_model_hub_nfs") else "copy"),
                    "shared_weights_enabled": row["target_kind"] == "ssh" and
                    (node.get("app_model_hub_nfs") is True or node.get("app_model_hub_local") is True),
                    "registered_models": registered,
                    "preparations": [record for key in model_ids() if (record := read_preparation(row["id"], key))]}
        descriptions = await asyncio.gather(*(describe(row) for row in rows["items"]
                                              if worker_deployment(row) and row["state"] != "removed"))
    targets = [{**target, "node_name": node_name(inventory.get((target["kind"], target["id"]), {}))}
               for target in access.get("targets", [])]
    models = await preparation_models()
    return {"targets": targets, "images": access.get("images", {}), "models": models, "nodes": nodes,
            "deployments": descriptions}


async def preparation_models():
    rows = await list_models([*(find_model(key) for key in MODELS), *workbench_models().values()])
    return [{"model_id": item["key"], "name": item["name"], "kind": item["kind"],
             "status": item["status"], "ready": item["status"] == "ready", "progress": item.get("progress"),
             "error": item.get("error")} for item in rows]


class Deploy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["ssh", "cluster"]
    node_id: str = Field(pattern=ID)
    request_key: str = Field(pattern=ID)
    cpu_millicores: int | None = Field(None, strict=True, ge=100, le=128_000)
    memory_mib: int | None = Field(None, strict=True, ge=16, le=1_048_576)


@router.post("/deployments", dependencies=[Depends(require_admin)])
async def deploy(data: Deploy):
    async with client() as connection:
        access = await scheduler(connection, "GET", f"backend-deployment-access/{settings.app_id}")
        target = next((row for row in access.get("targets", [])
                       if (row["kind"], row["id"]) == (data.kind, data.node_id)), None)
        image = access.get("images", {}).get(target["profile"]) if target else None
        if not image:
            raise HTTPException(403, "VOICE_COMPUTE_TARGET_UNAVAILABLE")
        budgets = {key: value for key, value in data.model_dump().items()
                   if key in {"cpu_millicores", "memory_mib"} and value is not None}
        return await scheduler(connection, "POST", "backend-deployments", json={
            "request_key": data.request_key, "target": target, "image": image, "container_port": 7070,
            "config": {"mode": MODE, "profile": target["profile"]},
            **budgets,
        })


async def require_deployment(connection, deployment_id: str) -> str:
    if len(deployment_id) != 32 or any(char not in "0123456789abcdef" for char in deployment_id):
        raise HTTPException(422, "VOICE_COMPUTE_DEPLOYMENT_INVALID")
    path = f"backend-deployments/{deployment_id}"
    row = await scheduler(connection, "GET", path)
    if not worker_deployment(row):
        raise HTTPException(404, "VOICE_COMPUTE_DEPLOYMENT_NOT_FOUND")
    return path


@router.delete("/deployments/{deployment_id}", dependencies=[Depends(require_admin)])
async def delete_deployment(deployment_id: str):
    async with deployment_change(deployment_id) as (connection, path):
        receipt = await scheduler(connection, "DELETE", path)
        for model_id in model_ids():
            preparation_path(deployment_id, model_id).unlink(missing_ok=True)
        return receipt


@router.delete("/deployments/{deployment_id}/models/{model_id}", dependencies=[Depends(require_admin)])
async def delete_model(deployment_id: str, model_id: str):
    if model_id not in model_ids():
        raise HTTPException(404, "VOICE_COMPUTE_MODEL_UNSUPPORTED")
    async with deployment_change(deployment_id) as (connection, path):
        receipt = await scheduler(connection, "DELETE", f"{path}/models/{model_id}")
        status_path = preparation_path(deployment_id, model_id)
        status_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(status_path.with_suffix(".disabled"), {"model_id": model_id})
        status_path.unlink(missing_ok=True)
        return receipt


@asynccontextmanager
async def deployment_change(deployment_id: str):
    if any(key[0] == deployment_id for key in _preparations) or deployment_id in _mutating:
        raise HTTPException(409, "VOICE_COMPUTE_PREPARATION_ACTIVE")
    _mutating.add(deployment_id)
    try:
        async with client() as connection:
            yield connection, await require_deployment(connection, deployment_id)
    finally:
        _mutating.discard(deployment_id)


def preparation_path(deployment_id: str, model_id: str) -> Path:
    return settings.data_dir / "compute-preparations" / f"{deployment_id}-{model_id}.json"


def read_preparation(deployment_id: str, model_id: str) -> dict | None:
    if not re.fullmatch(DEPLOYMENT_ID, deployment_id):
        return None
    try:
        record = json.loads(preparation_path(deployment_id, model_id).read_bytes())
    except FileNotFoundError:
        return None
    if record["state"] == "preparing" and (deployment_id, model_id) not in _preparations:
        return {**record, "state": "interrupted", "error": "VOICE_COMPUTE_PREPARATION_INTERRUPTED"}
    return record


class PrepareModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model_id: str = SENSEVOICE
    weight_mode: WeightMode


@router.post("/deployments/{deployment_id}/models", status_code=202, dependencies=[Depends(require_admin)])
async def prepare_model(deployment_id: str, data: PrepareModel):
    if data.model_id not in model_ids():
        raise HTTPException(404, "VOICE_COMPUTE_MODEL_UNSUPPORTED")
    key = (deployment_id, data.model_id)
    if key in _preparations:
        previous = read_preparation(*key)
        if previous and previous["weight_mode"] == data.weight_mode:
            return previous
        raise HTTPException(409, "VOICE_COMPUTE_PREPARATION_ACTIVE")
    async with deployment_change(deployment_id) as (connection, path):
        row = await scheduler(connection, "GET", path)
        if row["state"] != "running" or row.get("last_error"):
            raise HTTPException(409, "VOICE_COMPUTE_BACKEND_NOT_RUNNING")
        models = await scheduler(connection, "GET", f"{path}/models")
        if any(model["model_id"] == data.model_id for model in models["items"]):
            raise HTTPException(409, "VOICE_COMPUTE_MODEL_ALREADY_REGISTERED")
        return enqueue(key, path, data.weight_mode)


def enqueue(key: tuple[str, str], path: str, mode: WeightMode, *, automatic: bool = False) -> dict:
    record = {
        "model_id": key[1], "weight_mode": mode, "weight_source": None, "state": "preparing",
        "phase": "source_check", "received_bytes": 0, "total_bytes": 0, "error": None,
    }
    status_path = preparation_path(*key)
    status_path.parent.mkdir(parents=True, exist_ok=True)
    if not automatic:
        status_path.with_suffix(".disabled").unlink(missing_ok=True)
    write_json(status_path, record)
    args = (key, path, status_path, record)
    _preparations[key] = asyncio.create_task(
        run_preparation(*args, automatic=True) if automatic else run_preparation(*args)
    )
    return record


@router.post("/deployments/{deployment_id}/{action}", dependencies=[Depends(require_admin)])
async def lifecycle(deployment_id: str, action: Literal["start", "stop", "prepare"]):
    async with deployment_change(deployment_id) as (connection, path):
        return await prepare(connection, path) if action == "prepare" else await scheduler(connection, "POST", f"{path}/{action}")


async def run_preparation(key: tuple[str, str], path: str, status_path: Path, record: dict, *, automatic: bool = False):
    last_write = 0.0

    def progress(phase: str, source: str | None, received: int, total: int):
        nonlocal last_write
        now = monotonic()
        changed = (phase, source) != (record["phase"], record["weight_source"])
        record.update(phase=phase, weight_source=source, received_bytes=received, total_bytes=total)
        if changed or received == total or now - last_write >= 1:
            write_json(status_path, record)
            last_write = now

    try:
        async with client() as connection:
            await prepare(connection, path, record["weight_mode"], progress, model_id=key[1],
                          allow_target_download=not automatic)
        record.update(state="registered")
    except HTTPException as error:
        record.update(state="failed", error=error.detail)
    except (KeyError, OSError, ValueError):
        record.update(state="failed", error="VOICE_COMPUTE_PREPARATION_FAILED")
    except asyncio.CancelledError:
        record.update(state="interrupted", error="VOICE_COMPUTE_PREPARATION_INTERRUPTED")
        raise
    finally:
        try:
            write_json(status_path, record)
        finally:
            _preparations.pop(key, None)
            if record["state"] == "failed":
                _retry_after[key] = monotonic() + 120
            else:
                _retry_after.pop(key, None)


def source_files(model_id: str = SENSEVOICE) -> tuple[list[dict], dict[str, Path]]:
    try:
        return weight_files(model_id)
    except (KeyError, OSError, ValueError):
        raise HTTPException(409, "VOICE_COMPUTE_SOURCE_MODEL_UNAVAILABLE") from None


def repository(model_id: str) -> tuple[str, str, list[str]]:
    item = workbench_models().get(model_id) or find_model(model_id)
    return (item.get("source") or "ms", item.get("remote_repo") or item["modelscope_repo"],
            [file["path"] for file in item.get("shared_files", [])])


async def download_target_model(connection, path: str, model_id: str, report) -> None:
    source, repo, files = repository(model_id)
    repo_id = f"{source}://{repo}"
    downloads = f"{path}/model-hub/downloads"
    tasks = await scheduler(connection, "GET", downloads)
    job = next((row for row in tasks["items"] if row["model_id"] == repo_id
                and row["phase"] not in {"READY", "FAILED"}), None)
    if job is None:
        payload = {"source": source, "model_id": repo}
        if files:
            payload["files"] = files
        job = await scheduler(connection, "POST", downloads, json=payload)
    deadline = monotonic() + 6 * 60 * 60
    while monotonic() < deadline:
        tasks = await scheduler(connection, "GET", downloads)
        row = next((row for row in tasks["items"] if row["task_id"] == job["task_id"]), {})
        if row.get("phase") == "READY":
            return
        if row.get("phase") == "FAILED":
            raise HTTPException(409, "VOICE_COMPUTE_TARGET_DOWNLOAD_FAILED")
        report("downloading", "local", row.get("bytes_received") or 0, row.get("bytes_total") or 0)
        await asyncio.sleep(3)
    raise HTTPException(504, "VOICE_COMPUTE_TARGET_DOWNLOAD_PENDING")


async def reconcile_models() -> None:
    primary_ready = None
    async with client() as connection:
        deployments = await scheduler(connection, "GET", "backend-deployments")
        for row in deployments["items"]:
            deployment_id = row["id"]
            if (not worker_deployment(row) or row["state"] != "running" or row.get("last_error")
                or row.get("weight_reconfiguring") or deployment_id in _mutating
                or any(key[0] == deployment_id for key in _preparations)):
                continue
            path = f"backend-deployments/{deployment_id}"
            try:
                hub = await scheduler(connection, "GET", f"{path}/model-hub")
                ready = await scheduler(connection, "GET", f"{path}/models")
                mode = hub.get("configured_transport")
                if mode in {"local", "nfs"} and (hub["state"] != "ready" or hub["weight_transport"] != mode):
                    continue
                if mode == "nfs" and primary_ready is None:
                    primary_ready = {model["model_id"] for model in await preparation_models() if model["ready"]}
                remote = await scheduler(connection, "GET", f"{path}/model-hub/models") if mode == "local" else None
                available = {model["model_id"] for model in ready["items"]}
                for model_id in model_ids():
                    key = (deployment_id, model_id)
                    saved = preparation_path(*key)
                    if (model_id in available or saved.with_suffix(".disabled").exists()
                        or _retry_after.get(key, 0) > monotonic()):
                        continue
                    if mode == "nfs" and model_id not in (primary_ready or ()):
                        continue
                    if remote is not None:
                        source, repo, files = repository(model_id)
                        if not any(model["model_id"] == f"{source}://{repo}" and
                                   set(files).issubset(model.get("files") or []) for model in remote["items"]):
                            continue
                    elif mode != "nfs" and not saved.exists():
                        continue
                    enqueue(key, path, "auto", automatic=True)
                    break
            except HTTPException as error:
                logger.debug("Unable to reconcile voice models on %s: %s", deployment_id, error.detail)


async def _reconcile_loop() -> None:
    while True:
        try:
            await reconcile_models()
        except (HTTPException, ValueError, OSError, KeyError) as error:
            logger.debug("Unable to reconcile voice models: %s", error)
        await asyncio.sleep(15)


def start_reconciliation() -> None:
    global _poller
    _poller = asyncio.create_task(_reconcile_loop())


async def stop_reconciliation() -> None:
    tasks = [task for task in (_poller, *_preparations.values()) if task is not None]
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def prepare(connection: httpx.AsyncClient, path: str, mode: WeightMode = "auto",
                  progress: Callable[[str, str | None, int, int], None] | None = None, *,
                  model_id: str = SENSEVOICE, allow_target_download: bool = True):
    report = progress or (lambda *_: None)
    base = f"{path}/transfers"
    source = None
    configured = None
    weight_source = "shared"
    if mode == "copy":
        policy = await scheduler(connection, "GET", f"{path}/model-hub") if allow_target_download else {}
        if policy.get("configured_transport") in {"local", "nfs"}:
            raise HTTPException(409, "VOICE_COMPUTE_WEIGHT_POLICY_CONFLICT")
    if mode != "copy":
        try:
            report("mounting", "shared", 0, 0)
            share = await scheduler(connection, "GET", f"{path}/model-hub")
            configured = share.get("configured_transport")
            if share.get("state") != "ready" or (
                configured in {"local", "nfs"} and share.get("weight_transport") != configured
            ):
                raise HTTPException(409, "BACKEND_SHARED_MODEL_HUB_UNAVAILABLE")
            manifest = None
            if share.get("weight_transport") == "local" or (
                configured is None and share.get("weight_transport") == "nfs"
            ):
                weight_source = "local" if share.get("weight_transport") == "local" else "shared"
                try:
                    observed = await scheduler(connection, "GET", f"{path}/model-hub/models/{model_id}/manifest", timeout=310)
                except HTTPException as error:
                    if weight_source != "local" or not allow_target_download or error.detail not in _shared_errors:
                        raise
                    await download_target_model(connection, path, model_id, report)
                    observed = await scheduler(connection, "GET", f"{path}/model-hub/models/{model_id}/manifest", timeout=310)
                try:
                    verified = Manifest.model_validate(observed)
                except ValueError:
                    raise HTTPException(503, "VOICE_COMPUTE_SCHEDULER_UNAVAILABLE") from None
                if verified.source != "shared" or verified.model_id != model_id:
                    raise HTTPException(503, "VOICE_COMPUTE_SCHEDULER_UNAVAILABLE")
                manifest = verified.model_dump(exclude={"primary_verified"})
            if manifest is None:
                source = await asyncio.to_thread(source_files, model_id)
                files, paths = source
                shared = [
                    {**row, "shared_path": paths[row["file_id"]].relative_to(settings.modelhub_root.resolve()).as_posix()}
                    for row in files
                ]
                manifest = {"model_id": model_id, "files": shared, "source": "shared"}
            total = sum(row["size_bytes"] for row in manifest["files"])
            receipt = await scheduler(connection, "POST", base, json=manifest)
            transfer = receipt["transfer_id"]
            report("target_check", weight_source, 0, 0)
            await scheduler(connection, "POST", f"{base}/{transfer}/complete", timeout=310)
        except ValueError:
            if mode == "shared" or configured in {"local", "nfs"}:
                raise HTTPException(409, "VOICE_COMPUTE_SOURCE_NOT_SHARED") from None
        except HTTPException as error:
            if mode == "shared" or configured in {"local", "nfs"} or error.detail not in _shared_errors:
                raise
        else:
            report("registering", weight_source, total, total)
            return await scheduler(connection, "POST", f"{path}/models", json={"model_id": model_id, "transfer_id": transfer})
    files, paths = source if source is not None else await asyncio.to_thread(source_files, model_id)
    manifest = {"model_id": model_id, "files": files}
    total = sum(row["size_bytes"] for row in files)
    report("copying", "copy", 0, total)
    receipt = await scheduler(connection, "POST", base, json=manifest)
    transfer = receipt["transfer_id"]
    offsets = {item["file_id"]: item["received_bytes"] for item in receipt["files"]}
    copied = sum(offsets.values())
    report("copying", "copy", copied, total)
    for row in files:
        role = row["file_id"]
        offset = offsets[role]
        with paths[role].open("rb") as stream:
            stream.seek(offset)
            while offset < row["size_bytes"]:
                chunk = await asyncio.to_thread(stream.read, min(CHUNK_BYTES, row["size_bytes"] - offset))
                if not chunk:
                    raise HTTPException(409, "VOICE_COMPUTE_SOURCE_MODEL_CHANGED")
                reply = await scheduler(connection, "PUT", f"{base}/{transfer}/files/{role}",
                                        params={"offset": offset}, content=chunk,
                                        headers={"Content-Type": "application/octet-stream"})
                if reply.get("received_bytes") != offset + len(chunk):
                    raise HTTPException(409, "VOICE_COMPUTE_TRANSFER_RETRY")
                offset += len(chunk)
                copied += len(chunk)
                report("copying", "copy", copied, total)
    report("target_check", "copy", 0, 0)
    await scheduler(connection, "POST", f"{base}/{transfer}/complete", timeout=310)
    report("registering", "copy", total, total)
    return await scheduler(connection, "POST", f"{path}/models", json={"model_id": model_id, "transfer_id": transfer})


@router.post("/transcriptions")
async def transcriptions(
    request: Request,
    deployment_id: str = Form(pattern=DEPLOYMENT_ID),
    executor_id: str = Form(pattern=ID),
    language: str = Form(default="", pattern=r"^[a-zA-Z0-9_-]{0,24}$"),
    file: UploadFile = File(),
    force_admission: bool = Form(False),
    identity: Identity = Depends(_verify_user),
):
    if force_admission and not _admin(identity):
        raise HTTPException(403, "VOICE_COMPUTE_ADMIN_REQUIRED")
    if file.size is not None and file.size > MAX_AUDIO_BYTES:
        raise HTTPException(413, _REMOTE_AUDIO_TOO_LARGE)
    try:
        async with client() as connection:
            path = await require_deployment(connection, deployment_id)
            available = await scheduler(connection, "GET", f"{path}/models")
            chosen = next((item for item in available["items"]
                           if item["executor_id"] == executor_id and item["task_type"] == TASK_TYPE), None)
    except HTTPException as error:
        if error.detail == "BACKEND_TRANSFER_CONFLICT":
            raise _remote_failure("BACKEND_TRANSFER_CONFLICT") from None
        raise
    if not chosen:
        raise HTTPException(409, "VOICE_COMPUTE_PLACEMENT_UNAVAILABLE")

    try:
        limits = chosen.get("model_limits")
        if not isinstance(limits, dict):
            limits = remote_model_limits(chosen["model_id"])
        policy = segment_policy(limits)
    except FullTranscriptionError as error:
        raise _audio_preparation_error(error) from None

    with tempfile.TemporaryDirectory(prefix="vvoice-remote-") as directory:
        cancel = asyncio.Event()
        try:
            decoded = await decode_upload(file, Path(directory), cancel)
            parts = await asyncio.to_thread(split_parts, decoded.samples, policy)
        except FullTranscriptionError as error:
            raise _audio_preparation_error(error) from None
        except (OSError, ValueError):
            raise HTTPException(422, _REMOTE_AUDIO_UNSUPPORTED) from None

        if not parts:
            return {
                "deployment_id": deployment_id,
                "executor_id": executor_id,
                "node_id": chosen["node_id"],
                "task_id": None,
                "parts_total": 0,
                "transcription": merge_segment_transcripts([], [], decoded.duration),
            }

        results = []
        offsets = []
        receipt = None
        for part in parts:
            data = encode_wav_part(part.samples)
            parameters = {
                "size_bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "format": "wav",
                "language": language,
            }
            try:
                receipt, result = await execute_at(
                    request, identity, deployment_id, executor_id, TASK_TYPE,
                    parameters, data, force_admission, placement=chosen,
                )
            except HTTPException as error:
                if error.detail == "BACKEND_TRANSFER_CONFLICT":
                    raise _remote_failure("BACKEND_TRANSFER_CONFLICT") from None
                raise
            results.append(result)
            offsets.append(part.start)

    merged = merge_segment_transcripts(results, offsets, decoded.duration)
    if receipt is None:
        raise HTTPException(500, _REMOTE_AUDIO_PREP_FAILED)
    receipt.pop("model_id")
    return {**receipt, "parts_total": len(parts), "transcription": merged}


async def audio_input(file: UploadFile, language: str = "") -> tuple[bytes, dict]:
    data = await file.read(MAX_AUDIO_BYTES + 1)
    fmt = Path(file.filename or "").suffix.lower().lstrip(".")
    if not data or len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "VOICE_COMPUTE_AUDIO_SIZE")
    if fmt not in {"wav", "flac", "mp3", "ogg", "m4a"}:
        raise HTTPException(422, "VOICE_COMPUTE_AUDIO_FORMAT")
    return data, {"size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                  "format": fmt, "language": language}


class RemoteSpeech(SpeechParameters):
    deployment_id: str = Field(pattern=DEPLOYMENT_ID)
    executor_id: str = Field(pattern=ID)


@router.post("/speech")
async def speech(request: Request, data: RemoteSpeech, identity: Identity = Depends(_verify_user)):
    receipt, audio = await execute_at(request, identity, data.deployment_id, data.executor_id, SYNTHESIZE,
                                     data.model_dump(exclude={"deployment_id", "executor_id"}))
    return Response(audio, media_type="audio/mpeg", headers={
        "X-Execution-Node": receipt["node_id"], "X-Execution-Executor": receipt["executor_id"],
        "X-Execution-Deployment": receipt["deployment_id"],
    })


@router.post("/speakers/{action}")
async def compute_speaker(
    action: Literal["enroll", "identify", "verify"], request: Request, file: UploadFile = File(),
    deployment_id: str = Form(pattern=DEPLOYMENT_ID), executor_id: str = Form(pattern=ID),
    threshold: float = Form(DEFAULT_IDENTIFY_THRESHOLD, ge=0, le=1),
    name: str = Form("", max_length=64), speaker: str = Form("", max_length=96),
    identity: Identity = Depends(_verify_user),
):
    if action == "enroll":
        await require_admin(identity)
    store = open_speaker_store(settings.data_dir)
    enrolled = store.find(speaker) if action == "verify" else None
    if action == "verify" and enrolled is None:
        raise HTTPException(404, "VOICE_COMPUTE_SPEAKER_NOT_FOUND")
    audio, parameters = await audio_input(file)
    receipt, content = await execute_at(request, identity, deployment_id, executor_id, EMBED, parameters, audio)
    try:
        embedding = json.loads(content)
        model = receipt["model_id"]
        if action == "enroll":
            result = store.create(name, embedding, model)
        elif action == "identify":
            ranked = store.rank(embedding, limit=5)
            best = ranked[0] if ranked else None
            identified = bool(best and best["score"] >= threshold)
            result = {"object": "speaker.identification", "model": model, "threshold": threshold,
                      "identified": identified, "speaker": best if identified else None,
                      "score": best["score"] if best else 0.0, "ranked": ranked}
        else:
            match = next((row for row in store.rank(embedding) if row["id"] == enrolled["id"]), None)
            score = match["score"] if match else 0.0
            result = {"object": "speaker.verification", "model": model, "threshold": threshold,
                      "score": score, "verified": score >= threshold, "speaker": SpeakerStore.describe(enrolled)}
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    return {**receipt, "result": result}


async def read_output(connection, path: str, job: dict, file_id: str) -> bytes:
    output = job.get("result", {}).get("output")
    if (not isinstance(output, dict) or output.get("file_id") != file_id
            or type(output.get("size_bytes")) is not int or not 0 < output["size_bytes"] <= MAX_OUTPUT_BYTES
            or not isinstance(output.get("sha256"), str) or not re.fullmatch(r"[a-f0-9]{64}", output["sha256"])):
        raise HTTPException(502, "VOICE_COMPUTE_OUTPUT_INVALID")
    attempt_id = job.get("attempt_id")
    fence = job["fence"]
    if not attempt_id:
        attempts = await scheduler(connection, "GET", f"tasks/{job['task_id']}/attempts")
        attempt_id = next((row["attempt_id"] for row in attempts
                           if row["status"] == "succeeded" and row["fence"] == fence), None)
    if not isinstance(attempt_id, str) or not re.fullmatch(ID, attempt_id):
        raise HTTPException(502, "VOICE_COMPUTE_OUTPUT_INVALID")
    result = bytearray()
    size = output["size_bytes"]
    for offset in range(0, size, CHUNK_BYTES):
        data = await scheduler(connection, "GET", f"{path}/executions/{attempt_id}/outputs/{file_id}",
                               params={"offset": offset}, headers={"X-Scheduler-Fence": str(fence)})
        try:
            chunk = base64.b64decode(data["data_b64"], validate=True)
        except (KeyError, TypeError, binascii.Error):
            raise HTTPException(502, "VOICE_COMPUTE_OUTPUT_INVALID") from None
        if len(chunk) != min(CHUNK_BYTES, size - offset) or data.get("offset") != offset:
            raise HTTPException(502, "VOICE_COMPUTE_OUTPUT_INVALID")
        result.extend(chunk)
    if hashlib.sha256(result).hexdigest() != output["sha256"]:
        raise HTTPException(502, "VOICE_COMPUTE_OUTPUT_INVALID")
    return bytes(result)


async def execute_at(request: Request, identity: Identity, deployment_id: str, executor_id: str,
                     task_type: str, parameters: dict, data: bytes = b"", force_admission: bool = False,
                     placement: dict | None = None):
    if force_admission and not _admin(identity):
        raise HTTPException(403, "VOICE_COMPUTE_ADMIN_REQUIRED")
    async with client() as connection:
        path = await require_deployment(connection, deployment_id)
        if placement is None:
            available = await scheduler(connection, "GET", f"{path}/models")
            chosen = next((item for item in available["items"]
                           if item["executor_id"] == executor_id and item["task_type"] == task_type), None)
        else:
            chosen = placement
        if not chosen:
            raise HTTPException(409, "VOICE_COMPUTE_PLACEMENT_UNAVAILABLE")
        key = uuid4().hex
        scheduling = {"force_admission": True} if force_admission else {}
        headers = {"Idempotency-Key": key, **operator_headers(scheduling, request.headers.get("authorization", ""))}
        job = await scheduler(connection, "POST", "tasks", headers=headers, json={
            "protocol_version": 1, "app_task_id": key, "scheduling": scheduling,
            "executor": {"id": executor_id, "contract_version": "1", "task_type": task_type},
            "parameters": parameters,
        })
        task_path = f"tasks/{job['task_id']}"
        deadline = monotonic() + 180
        uploaded_attempt = None
        completed = False
        try:
            while monotonic() < deadline:
                if await request.is_disconnected():
                    raise HTTPException(499, "VOICE_COMPUTE_CALLER_DISCONNECTED")
                state = job["status"]
                if state in {"succeeded", "failed", "cancelled"}:
                    completed = True
                    if state != "succeeded":
                        result = job.get("result")
                        code = result.get("code") if isinstance(result, dict) else None
                        raise _remote_failure(code)
                    if job["executor_id"] != executor_id or job["node_id"] != chosen["node_id"]:
                        raise HTTPException(502, "VOICE_COMPUTE_PLACEMENT_MISMATCH")
                    file_id = {SYNTHESIZE: "speech.mp3", EMBED: "embedding.json"}.get(task_type)
                    result = await read_output(connection, path, job, file_id) if file_id else job["result"]
                    return ({"deployment_id": deployment_id, "task_id": job["task_id"],
                             "node_id": job["node_id"], "executor_id": executor_id,
                             "model_id": chosen.get("model_id")}, result)
                if data and job.get("attempt_id") and state in {"assigned", "running"} and job["attempt_id"] != uploaded_attempt:
                    payload_path = f"{path}/executions/{job['attempt_id']}/inputs/reference"
                    for offset in range(0, len(data), CHUNK_BYTES):
                        chunk = data[offset:offset + CHUNK_BYTES]
                        try:
                            reply = await scheduler(connection, "PUT", payload_path, params={"offset": offset}, content=chunk,
                                                    headers={"Content-Type": "application/octet-stream",
                                                             "X-Scheduler-Fence": str(job["fence"])})
                        except HTTPException as error:
                            if task_type == TASK_TYPE and error.detail == "BACKEND_TRANSFER_CONFLICT":
                                raise _remote_failure("BACKEND_TRANSFER_CONFLICT") from None
                            raise
                        if reply.get("received_bytes") != offset + len(chunk):
                            raise HTTPException(409, "VOICE_COMPUTE_INPUT_TRANSFER_FAILED")
                    uploaded_attempt = job["attempt_id"]
                await asyncio.sleep(0.5)
                job = await scheduler(connection, "GET", task_path)
            raise HTTPException(504, "VOICE_COMPUTE_TRANSCRIPTION_TIMEOUT")
        finally:
            if not completed:
                try:
                    await asyncio.shield(scheduler(connection, "POST", f"{task_path}/cancel", timeout=5))
                except HTTPException:
                    pass
