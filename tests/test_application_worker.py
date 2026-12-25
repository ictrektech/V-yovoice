import asyncio
import base64
import hashlib
import json

import numpy as np
from fastapi.testclient import TestClient
from fastapi import HTTPException
import pytest

from vvoice.worker import build_worker
from vvoice.worker_models import SENSEVOICE_LIMITS


def test_nfs_reconciliation_only_prepares_ready_primary_models(monkeypatch, tmp_path):
    from contextlib import asynccontextmanager
    from dataclasses import replace

    from vvoice import compute

    deployment = "a" * 32
    ready_model = "sensevoice-int8"
    enqueued = []

    @asynccontextmanager
    async def client():
        yield None

    async def scheduler(_connection, _method, path):
        if path == "backend-deployments":
            return {"items": [{"id": deployment, "app_id": compute.settings.app_id, "state": "running",
                               "config": {"mode": compute.MODE}}]}
        if path.endswith("/model-hub"):
            return {"state": "ready", "weight_transport": "nfs", "configured_transport": "nfs"}
        return {"items": []}

    async def preparation_models():
        return [{"model_id": "vits-zh", "ready": False}, {"model_id": ready_model, "ready": True}]

    def enqueue(key, _path, mode, *, automatic):
        enqueued.append((key, mode, automatic))

    monkeypatch.setattr(compute, "settings", replace(compute.settings, data_dir=tmp_path))
    monkeypatch.setattr(compute, "client", client)
    monkeypatch.setattr(compute, "scheduler", scheduler)
    monkeypatch.setattr(compute, "preparation_models", preparation_models)
    monkeypatch.setattr(compute, "model_ids", lambda: ["vits-zh", ready_model])
    monkeypatch.setattr(compute, "enqueue", enqueue)

    asyncio.run(compute.reconcile_models())

    assert enqueued == [((deployment, ready_model), "auto", True)]


@pytest.mark.parametrize("inventory", [None, {}, {"items": [{
    "id": "remote-a", "name": "Compute A", "profile": "jetson-orin", "status": "offline",
    "connection_error": "NODE_SSH_AUTH_REJECTED", "ssh_user": "fixture-user", "has_key": True,
}]}])
def test_deployment_overview_returns_node_diagnostics(inventory, monkeypatch):
    import httpx
    from fastapi import FastAPI

    from vvoice import compute
    from vvoice.dialogue import Identity

    def exchange(request):
        path = request.url.path
        if path == "/managed-nodes":
            if inventory is None:
                return httpx.Response(503, json={"code": "NODE_MANAGER_UNAVAILABLE"})
            data = inventory
        elif path.startswith("/backend-deployment-access/"):
            data = {"targets": [], "images": {"jetson-orin": "registry.example/voice:orin"}}
        else:
            assert path == "/backend-deployments"
            data = {"items": []}
        return httpx.Response(200, json={"code": "OK", "data": data})

    async def preparation_models():
        return []

    monkeypatch.setattr(compute, "client", lambda: httpx.AsyncClient(
        base_url="http://scheduler", transport=httpx.MockTransport(exchange)))
    monkeypatch.setattr(compute, "preparation_models", preparation_models)
    app = FastAPI()
    app.include_router(compute.router)
    app.dependency_overrides[compute._verify_user] = lambda: Identity(subject="fixture", role="system_admin")
    with TestClient(app) as client:
        response = client.get("/api/v1/compute/deployments")
    assert response.status_code == 200
    expected = None if inventory is None else [{
        "kind": "ssh", "id": "remote-a", "name": "Compute A", "profile": "jetson-orin",
        "status": "offline", "connection_error": "NODE_SSH_AUTH_REJECTED",
    }] if inventory else []
    assert response.json()["nodes"] == expected


def test_model_preparation_route_reaches_the_registration_handler(monkeypatch, tmp_path):
    from contextlib import asynccontextmanager
    from dataclasses import replace

    from fastapi import FastAPI

    from vvoice import compute
    from vvoice.dialogue import Identity

    deployment = "1" * 32
    model = "audiocpp-generaluser-gs-sf2"
    pending = []

    @asynccontextmanager
    async def deployment_change(deployment_id):
        assert deployment_id == deployment
        yield None, f"backend-deployments/{deployment}"

    async def scheduler(_connection, method, path):
        assert method == "GET"
        return {"items": []} if path.endswith("/models") else {"state": "running"}

    async def prepare(key, _path, _status_path, record):
        pending.append((key, record["weight_mode"]))
        compute._preparations.pop(key, None)

    monkeypatch.setattr(compute, "settings", replace(compute.settings, data_dir=tmp_path))
    monkeypatch.setattr(compute, "deployment_change", deployment_change)
    monkeypatch.setattr(compute, "scheduler", scheduler)
    monkeypatch.setattr(compute, "run_preparation", prepare)
    app = FastAPI()
    app.include_router(compute.router)
    app.dependency_overrides[compute._verify_user] = lambda: Identity(subject="fixture", role="system_admin")
    with TestClient(app) as client:
        response = client.post(f"/api/v1/compute/deployments/{deployment}/models",
                               json={"model_id": model, "weight_mode": "shared"})
        assert response.status_code == 202
        assert response.json()["model_id"] == model
    assert pending == [((deployment, model), "shared")]


def test_workbench_copied_model_keeps_native_sidecars_adjacent(monkeypatch, tmp_path):
    from pathlib import Path

    from vvoice import worker_execution

    files = {}
    for role, name in enumerate(("phonon-31m-en-q8_0.gguf", "default-voice.safetensors")):
        source = tmp_path / "weights" / "fixture-transfer" / "files" / f"file_{role}" / name
        source.parent.mkdir(parents=True)
        source.write_bytes(name.encode())
        files[f"mirrors/gradium/phonon-31m-en-audiocpp/{name}"] = str(source)
    original = {path: Path(path).stat().st_ctime_ns for path in files.values()}
    operation = tmp_path / "attempts" / "fixture" / "operation.json"
    operation.parent.mkdir(parents=True)
    operation.write_text(json.dumps({"model_id": "audiocpp-gradium-phonon-31m-en-q8", "packages": files,
                                     "copied_packages": list(files)}))

    def run(arguments, *, env, check):
        base = Path(env["MODEL_HUB_SHARED_MODELS_PATH"]) / "export/ms/vivibit/v-voice-audiocpp-gguf/current"
        for relative, source in files.items():
            target = base / relative
            assert not target.is_symlink()
            assert target.read_bytes() == Path(source).read_bytes()
        Path(arguments[-1]).write_bytes(b"fixture output")

    monkeypatch.setattr(worker_execution.subprocess, "run", run)
    worker_execution.execute_operation(operation)
    assert (operation.parent / "workbench.zip").read_bytes() == b"fixture output"
    assert {path: Path(path).stat().st_ctime_ns for path in files.values()} == original


def test_worker_copy_verification_and_cancellation(tmp_path, monkeypatch):
    token = "a" * 64
    monkeypatch.setenv("V_SCHEDULER_BACKEND_CHANNEL_TOKEN", token)
    monkeypatch.setenv("VVOICE_DATA_DIR", str(tmp_path))
    encoded = base64.b64encode(json.dumps({
        "mode": "application-backend-v1", "profile": "amd-cpu",
    }).encode()).decode()
    headers = {"Authorization": f"Bearer {token}"}
    channel = "/scheduler"
    data = {"model": ("model.int8.onnx", b"model-bytes"), "tokens": ("tokens.txt", b"1 token")}
    with TestClient(build_worker(encoded)) as client:
        assert client.get("/health").json()["profile"] == "amd-cpu"
        assert client.get("/v1/models", headers=headers).status_code == 404
        assert client.get(channel + "/capabilities").status_code == 401
        assert client.get(channel + "/capabilities", headers=headers).json()["async_models"] == []
        manifest = {"model_id": "sensevoice-int8", "files": [
            {"file_id": role, "path": name, "size_bytes": len(blob), "sha256": hashlib.sha256(blob).hexdigest()}
            for role, (name, blob) in data.items()
        ]}
        response = client.post(channel + "/transfers", json=manifest, headers=headers)
        assert response.status_code == 200
        transfer = channel + "/transfers/" + response.json()["transfer_id"]
        assert client.post(transfer + "/complete", headers=headers).status_code == 409
        for role, (_, blob) in data.items():
            result = client.put(transfer + f"/files/{role}?offset=0", content=blob,
                                headers={**headers, "Content-Type": "application/octet-stream"})
            assert result.json()["received_bytes"] == len(blob)
        assert client.post(transfer + "/complete", headers=headers).json()["verified"] is True
        assert client.get(channel + "/capabilities", headers=headers).json()["async_models"] == [
            {"id": "sensevoice-int8", "task_type": "voice.transcribe", "model_limits": SENSEVOICE_LIMITS},
        ]
        command = {"task_id": "task-one", "fence": 1}
        endpoint = channel + "/executions/attempt-one"
        cancelled = client.post(endpoint + "/cancel", json=command, headers=headers)
        assert cancelled.json()["status"] == "cancelled"
        assert cancelled.json()["stopped"] is True
        assert client.post(endpoint + "/start", json=command, headers=headers).json() == cancelled.json()
        assert client.post(endpoint + "/inspect", json={**command, "fence": 2}, headers=headers).status_code == 409
        assert client.delete(channel + "/transfers/models/sensevoice-int8", headers=headers).json() == {
            "deleted_transfers": 1,
        }


def test_transcription_retries_once_and_keeps_input(tmp_path, monkeypatch):
    from vvoice import worker_execution

    attempt = "attempt-retry"
    directory = tmp_path / attempt
    directory.mkdir()
    operation = directory / "operation.json"
    operation.write_text(json.dumps({"model_id": "sensevoice-int8"}))
    (directory / "reference").write_bytes(b"audio")
    calls = []

    class Process:
        pid = 12345

        def __init__(self, code):
            self.code = code

        def poll(self):
            return self.code

        def wait(self, timeout=None):
            return self.code

    def popen(_args, **kwargs):
        calls.append(kwargs)
        (directory / "transcription.json").write_text(json.dumps({"text": "retried"}))
        return Process(0)

    monkeypatch.setattr(worker_execution.subprocess, "Popen", popen)
    worker = worker_execution.ComputeWorker(tmp_path, None, "cuda", 4)
    worker._operations[attempt] = operation
    worker._leases[attempt] = 30
    worker.active[attempt] = (Process(1), float("inf"))

    assert worker.receipt(attempt)["stage"] == "retrying_transcription"
    assert (directory / "reference").is_file()
    assert len(calls) == 1

    assert worker.receipt(attempt)["status"] == "succeeded"
    assert not (directory / "reference").exists()
    assert len(calls) == 1


def test_remote_transcription_returns_only_the_selected_execution(monkeypatch):
    import httpx
    from fastapi import FastAPI

    from vvoice import compute
    from vvoice.dialogue import Identity
    from vvoice.full_transcription import DecodedAudio, SpeechPart

    deployment = "1" * 32
    executor = "app-remote-fixture"
    attempt = "attempt-one"
    samples = np.zeros(16000, dtype=np.float32)
    audio = compute.encode_wav_part(samples)
    model = {
        "deployment_id": deployment, "model_id": "sensevoice-int8",
        "executor_id": executor, "node_id": "selected-orin",
        "profile": "jetson-orin", "task_type": "voice.transcribe",
    }
    observed = []
    actual_node = ["selected-orin"]
    forced = []

    async def decode_upload(_file, _directory, _cancel):
        return DecodedAudio(samples=samples, duration=1.0, source_sample_rate=48000,
                            source_channels=1, source_sha256="fixture")

    monkeypatch.setattr(compute, "decode_upload", decode_upload)
    monkeypatch.setattr(compute, "split_parts", lambda _samples, _policy: [SpeechPart(0, 0.0, samples)])

    def exchange(request):
        path = request.url.path
        record = {"task_id": "scheduler-task", "executor_id": executor,
                  "attempt_id": attempt, "fence": 1, "node_id": actual_node[0]}
        if path == f"/backend-deployments/{deployment}":
            result = {"app_id": "com.ictrek.v-voice", "state": "running", "config": {"mode": compute.MODE}}
        elif path == f"/backend-deployments/{deployment}/models":
            result = {"items": [model]}
        elif path == "/tasks":
            task = json.loads(request.content)
            assert task["executor"]["id"] == executor
            assert task["parameters"]["sha256"] == hashlib.sha256(audio).hexdigest()
            if task["scheduling"].get("force_admission"):
                assert request.headers["X-VScheduler-Admin-Authorization"] == "Bearer fixture-admin"
                forced.append(True)
            else:
                assert "X-VScheduler-Admin-Authorization" not in request.headers
            observed.append("queued")
            result = {**record, "status": "queued", "attempt_id": None}
        elif path == f"/backend-deployments/{deployment}/executions/{attempt}/inputs/reference":
            assert request.content == audio
            assert request.headers["X-Scheduler-Fence"] == "1"
            observed.append("upload")
            result = {"received_bytes": len(audio)}
        else:
            assert path == "/tasks/scheduler-task"
            result = ({**record, "status": "succeeded", "result": {"text": "fixture transcript"}}
                      if observed[-1] == "upload"
                      else {**record, "status": "assigned"})
            if result["status"] == "assigned":
                observed.append("assign")
        return httpx.Response(200, json={"code": "OK", "data": result})

    monkeypatch.setattr(compute, "client", lambda: httpx.AsyncClient(
        base_url="http://scheduler.test/", transport=httpx.MockTransport(exchange),
    ))
    app = FastAPI()
    app.include_router(compute.router)
    app.dependency_overrides[compute._verify_user] = lambda: Identity(subject="fixture", role="user")
    with TestClient(app) as client:
        for node, code in [("selected-orin", 200), ("other-node", 502)]:
            actual_node[0] = node
            response = client.post("/api/v1/compute/transcriptions",
                                   data={"deployment_id": deployment, "executor_id": executor},
                                   files={"file": ("sample.wav", audio)})
            assert response.status_code == code
            if code == 200:
                assert response.json()["node_id"] == "selected-orin"
                assert response.json()["executor_id"] == executor
            else:
                assert response.json()["detail"] == "VOICE_COMPUTE_PLACEMENT_MISMATCH"
        form = {"deployment_id": deployment, "executor_id": executor, "force_admission": "true"}
        files = {"file": ("sample.wav", audio)}
        response = client.post("/api/v1/compute/transcriptions", data=form, files=files)
        assert response.status_code == 403
        assert response.json()["detail"] == "VOICE_COMPUTE_ADMIN_REQUIRED"
        app.dependency_overrides[compute._verify_user] = lambda: Identity(subject="admin", role="system_admin")
        actual_node[0] = "selected-orin"
        approved = client.post("/api/v1/compute/transcriptions", data=form, files=files,
                               headers={"Authorization": "Bearer fixture-admin"})
        assert approved.status_code == 200
    assert forced == [True]
    assert observed == ["queued", "assign", "upload"] * 3


def test_remote_transcription_splits_audio_and_merges_parts(monkeypatch):
    import httpx
    from fastapi import FastAPI

    from vvoice import compute
    from vvoice.dialogue import Identity
    from vvoice.full_transcription import DecodedAudio, SpeechPart

    deployment = "2" * 32
    executor = "remote-parts"
    samples = np.zeros(12_000, dtype=np.float32)
    parts = [SpeechPart(0, 0.0, samples[:8_000]), SpeechPart(1, 0.5, samples[8_000:])]
    decoded = DecodedAudio(samples=samples, duration=0.75, source_sample_rate=48_000,
                           source_channels=1, source_sha256="fixture")
    submitted = []
    uploaded = {}

    async def decode_upload(_file, _directory, _cancel):
        return decoded

    monkeypatch.setattr(compute, "decode_upload", decode_upload)
    monkeypatch.setattr(compute, "split_parts", lambda _samples, _policy: parts)
    monkeypatch.setattr(compute, "remote_model_limits", lambda _model: {
        "duration_seconds": 20, "sample_rate": 16_000, "input_bytes": 1_048_576,
    })

    def exchange(request):
        path = request.url.path
        task_id = f"task-{len(submitted)}"
        attempt = f"attempt-{len(submitted)}"
        record = {"task_id": task_id, "executor_id": executor,
                  "attempt_id": None, "fence": 1, "node_id": "selected-orin"}
        if path == f"/backend-deployments/{deployment}":
            result = {"app_id": "com.ictrek.v-voice", "state": "running", "config": {"mode": compute.MODE}}
        elif path == f"/backend-deployments/{deployment}/models":
            result = {"items": [{
                "deployment_id": deployment, "model_id": "sensevoice-int8",
                "executor_id": executor, "node_id": "selected-orin",
                "profile": "jetson-orin", "task_type": compute.TASK_TYPE,
            }]}
        elif path == "/tasks":
            body = json.loads(request.content)
            submitted.append(body)
            task_id = f"task-{len(submitted)}"
            record["task_id"] = task_id
            result = {**record, "status": "queued"}
        elif path.startswith("/tasks/task-"):
            task_id = path.rsplit("/", 1)[-1]
            index = int(task_id.rsplit("-", 1)[-1]) - 1
            if task_id not in uploaded:
                result = {**record, "task_id": task_id, "attempt_id": f"attempt-{index + 1}",
                          "status": "assigned"}
            else:
                result = {**record, "task_id": task_id, "status": "succeeded",
                          "result": {"text": ["hello", "world"][index]}}
        elif "/executions/" in path:
            attempt = path.split("/executions/", 1)[1].split("/", 1)[0]
            index = int(attempt.rsplit("-", 1)[-1]) - 1
            task_id = f"task-{index + 1}"
            uploaded[task_id] = bytes(request.content)
            result = {"received_bytes": len(uploaded[task_id])}
        else:
            raise AssertionError(path)
        return httpx.Response(200, json={"code": "OK", "data": result})

    monkeypatch.setattr(compute, "client", lambda: httpx.AsyncClient(
        base_url="http://scheduler.test/", transport=httpx.MockTransport(exchange),
    ))
    app = FastAPI()
    app.include_router(compute.router)
    app.dependency_overrides[compute._verify_user] = lambda: Identity(subject="fixture", role="user")
    with TestClient(app) as client:
        response = client.post("/api/v1/compute/transcriptions",
                               data={"deployment_id": deployment, "executor_id": executor},
                               files={"file": ("sample.wav", b"source")})
    assert response.status_code == 200
    body = response.json()
    assert body["parts_total"] == 2
    assert body["transcription"]["text"] == "hello world"
    assert len(submitted) == 2
    assert len(uploaded) == 2
    assert all(item["parameters"]["format"] == "wav" for item in submitted)


def test_remote_transcription_maps_worker_input_conflict(monkeypatch):
    import httpx
    from fastapi import FastAPI

    from vvoice import compute
    from vvoice.dialogue import Identity
    from vvoice.full_transcription import DecodedAudio, SpeechPart

    deployment = "3" * 32
    executor = "remote-conflict"

    async def decode_upload(_file, _directory, _cancel):
        return DecodedAudio(samples=np.zeros(8_000, dtype=np.float32), duration=0.5,
                            source_sample_rate=48_000, source_channels=1, source_sha256="fixture")

    monkeypatch.setattr(compute, "decode_upload", decode_upload)
    monkeypatch.setattr(compute, "split_parts", lambda samples, _policy: [SpeechPart(0, 0.0, samples)])
    monkeypatch.setattr(compute, "remote_model_limits", lambda _model: {
        "duration_seconds": 20, "sample_rate": 16_000, "input_bytes": 1_048_576,
    })

    def exchange(request):
        path = request.url.path
        if path == f"/backend-deployments/{deployment}":
            result = {"app_id": "com.ictrek.v-voice", "state": "running", "config": {"mode": compute.MODE}}
        elif path == f"/backend-deployments/{deployment}/models":
            result = {"items": [{
                "deployment_id": deployment, "model_id": "sensevoice-int8",
                "executor_id": executor, "node_id": "selected-orin",
                "profile": "jetson-orin", "task_type": compute.TASK_TYPE,
            }]}
        elif path == "/tasks":
            result = {"task_id": "conflict-task", "executor_id": executor,
                      "attempt_id": None, "fence": 1, "node_id": "selected-orin", "status": "queued"}
        elif path == "/tasks/conflict-task":
            result = {"task_id": "conflict-task", "executor_id": executor,
                      "attempt_id": "conflict-attempt", "fence": 1,
                      "node_id": "selected-orin", "status": "assigned"}
        elif path == "/tasks/conflict-task/cancel":
            result = {"task_id": "conflict-task", "status": "cancelled"}
        elif "/executions/conflict-attempt/inputs/reference" in path:
            return httpx.Response(409, json={"code": "BACKEND_TRANSFER_CONFLICT"})
        else:
            raise AssertionError(path)
        return httpx.Response(200, json={"code": "OK", "data": result})

    monkeypatch.setattr(compute, "client", lambda: httpx.AsyncClient(
        base_url="http://scheduler.test/", transport=httpx.MockTransport(exchange),
    ))
    app = FastAPI()
    app.include_router(compute.router)
    app.dependency_overrides[compute._verify_user] = lambda: Identity(subject="fixture", role="user")
    with TestClient(app) as client:
        response = client.post("/api/v1/compute/transcriptions",
                               data={"deployment_id": deployment, "executor_id": executor},
                               files={"file": ("sample.wav", b"source")})
    assert response.status_code == 409
    assert response.json()["detail"] != "BACKEND_TRANSFER_CONFLICT"
    assert response.json()["detail"] == compute._REMOTE_INPUT_REJECTED


def test_remote_transcription_maps_preparation_limits():
    from vvoice import compute
    from vvoice.full_transcription import FullTranscriptionError

    assert compute._audio_preparation_error(
        FullTranscriptionError(413, "audio_file_too_large", "too large")
    ).detail == compute._REMOTE_AUDIO_TOO_LARGE
    assert compute._audio_preparation_error(
        FullTranscriptionError(503, "invalid_model_calibration", "bad limits")
    ).detail == compute._REMOTE_MODEL_LIMITS_UNAVAILABLE


@pytest.mark.parametrize(('mode', 'shared_ready', 'expected'), [
    ('copy', True, 'copy'),
    ('shared', True, 'shared'),
    ('shared', False, None),
    ('auto', False, 'copy'),
])
def test_weight_mode_is_honored(monkeypatch, tmp_path, mode, shared_ready, expected):
    from dataclasses import replace
    from vvoice import compute

    source = tmp_path / 'model.int8.onnx'
    source.write_bytes(b'fixture')
    manifest = {'file_id': 'model', 'path': source.name, 'size_bytes': 7, 'sha256': '0' * 64}
    monkeypatch.setattr(compute, 'settings', replace(compute.settings, modelhub_root=tmp_path))
    monkeypatch.setattr(compute, 'source_files', lambda _model_id: ([manifest], {'model': source}))
    calls = []

    async def request(_client, method, path, **kwargs):
        calls.append((method, path, kwargs))
        if path.endswith('/model-hub'):
            return {'state': 'ready' if shared_ready else 'unavailable'}
        if path.endswith('/transfers'):
            return {'transfer_id': 'receipt', 'files': [{'file_id': 'model', 'received_bytes': 3}]}
        if method == 'PUT':
            assert kwargs['params'] == {'offset': 3}
            assert kwargs['content'] == b'ture'
            return {'received_bytes': 7}
        if path.endswith('/models'):
            return {'model_id': 'sensevoice-int8'}
        return {}

    monkeypatch.setattr(compute, 'scheduler', request)
    if expected is None:
        with pytest.raises(HTTPException, match='BACKEND_SHARED_MODEL_HUB_UNAVAILABLE'):
            asyncio.run(compute.prepare(None, 'deployment', mode))
        assert len(calls) == 1
        return
    assert asyncio.run(compute.prepare(None, 'deployment', mode))['model_id'] == 'sensevoice-int8'
    transfer = next(kw['json'] for _, path, kw in calls if path.endswith('/transfers'))
    assert transfer.get('source', 'copy') == expected
    assert any(method == 'PUT' for method, _, _ in calls) == (expected == 'copy')
    if mode == 'copy':
        assert calls[0][:2] == ('GET', 'deployment/model-hub')


@pytest.mark.parametrize("transport", ["local", "nfs"])
def test_shared_worker_prepares_without_primary_weights(monkeypatch, tmp_path, transport):
    from vvoice import compute
    from vvoice.catalog import catalog, model_root
    from vvoice.worker_weights import WeightStore

    model_id = "sensevoice-int8"
    item = next(item for item in catalog() if item["key"] == model_id)
    share = tmp_path / "share"
    root = model_root(item, share)
    root.mkdir(parents=True)
    for name in item["runtime"]["files"].values():
        (root / name).write_bytes(name.encode())
    original_init = WeightStore.__init__
    monkeypatch.setattr(WeightStore, "__init__", lambda self, _root, _share: original_init(self, tmp_path / "worker", share))
    monkeypatch.setattr(WeightStore, "shared_scope", lambda self: share if transport == "nfs" else share / "export")
    monkeypatch.setattr(compute, "source_files", lambda _: pytest.fail("主节点不应读取权重"))
    token = "a" * 64
    monkeypatch.setenv("V_SCHEDULER_BACKEND_CHANNEL_TOKEN", token)
    worker = build_worker(base64.b64encode(json.dumps({"mode":"application-backend-v1","profile":"arm-cpu"}).encode()).decode())
    with TestClient(worker, headers={"Authorization": "Bearer " + token}) as client:
        async def request(_client, method, path, **kwargs):
            assert method != "PUT"
            suffix = path.removeprefix("deployment")
            if suffix == "/models":
                return {"model_id": model_id, **kwargs["json"]}
            response = client.request(method, "/scheduler" + suffix, json=kwargs.get("json"))
            assert response.status_code == 200, response.text
            data = response.json()
            return {**data, "weight_transport": transport} if suffix == "/model-hub" else data

        monkeypatch.setattr(compute, "scheduler", request)
        result = asyncio.run(compute.prepare(None, "deployment", "shared"))
    assert result["model_id"] == model_id
    assert (tmp_path / "worker" / result["transfer_id"] / "verified.json").is_file()
    assert not (tmp_path / "worker" / result["transfer_id"] / "files").exists()


def test_speech_output_is_bound_to_selected_node_and_verified(monkeypatch):
    import httpx
    from fastapi import FastAPI
    from vvoice import compute
    from vvoice.dialogue import Identity

    deployment = "2" * 32
    audio = b"test mp3 output"
    digest = hashlib.sha256(audio).hexdigest()
    actual = ["spark-two"]
    reads = []

    def exchange(request):
        path = request.url.path
        if path == f"/backend-deployments/{deployment}":
            result = {"app_id": "com.ictrek.v-voice", "config": {"mode": compute.MODE}}
        elif path.endswith("/models"):
            result = {"items": [{"executor_id": "tts-second", "model_id": "vits-zh",
                                 "node_id": "spark-two", "task_type": "voice.synthesize"}]}
        elif path == "/tasks":
            body = json.loads(request.content)
            assert body["executor"] == {"id": "tts-second", "contract_version": "1", "task_type": "voice.synthesize"}
            assert body["parameters"] == {"input": "测试", "voice": "default"}
            result = {"task_id": "speech-job", "executor_id": "tts-second", "status": "succeeded",
                      "node_id": actual[0], "attempt_id": "attempt", "fence": 1,
                      "result": {"output": {"file_id": "speech.mp3", "size_bytes": len(audio), "sha256": digest}}}
        else:
            assert path == f"/backend-deployments/{deployment}/executions/attempt/outputs/speech.mp3"
            assert request.headers["X-Scheduler-Fence"] == "1"
            reads.append(request.url.params["offset"])
            result = {"offset": 0, "data_b64": base64.b64encode(audio).decode()}
        return httpx.Response(200, json={"code": "OK", "data": result})

    monkeypatch.setattr(compute, "client", lambda: httpx.AsyncClient(
        base_url="http://scheduler.test/", transport=httpx.MockTransport(exchange),
    ))
    app = FastAPI()
    app.include_router(compute.router)
    app.dependency_overrides[compute._verify_user] = lambda: Identity(subject="fixture", role="user")
    body = {"deployment_id": deployment, "executor_id": "tts-second", "input": "测试"}
    with TestClient(app) as client:
        response = client.post("/api/v1/compute/speech", json=body)
        assert response.status_code == 200 and response.content == audio
        assert response.headers["X-Execution-Node"] == "spark-two"
        actual[0] = "spark-other"
        assert client.post("/api/v1/compute/speech", json=body).status_code == 502
    assert reads == ["0"]


@pytest.mark.parametrize("model_id", ["qwen3-asr-0.6b", "qwen3-asr-1.7b"])
def test_qwen3_asr_worker_supports_shared_prepare(monkeypatch, tmp_path, model_id):
    from vvoice import compute
    from vvoice.catalog import catalog, model_root
    from vvoice.worker_models import TRANSCRIBE, model_ids, model_spec
    from vvoice.worker_weights import WeightStore

    assert model_id in model_ids()
    task_type, files, limits = model_spec(model_id)
    assert task_type == TRANSCRIBE
    assert set(files) == {"model"}
    assert limits == SENSEVOICE_LIMITS

    item = next(item for item in catalog() if item["key"] == model_id)
    share = tmp_path / "share"
    root = model_root(item, share)
    for rel in item["runtime"]["files"].values():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(rel.encode())

    original_init = WeightStore.__init__
    monkeypatch.setattr(WeightStore, "__init__", lambda self, _root, _share: original_init(self, tmp_path / "worker", share))
    monkeypatch.setattr(WeightStore, "shared_scope", lambda self: share / "export")
    monkeypatch.setattr(compute, "source_files", lambda _: pytest.fail("主节点不应读取权重"))
    token = "b" * 64
    monkeypatch.setenv("V_SCHEDULER_BACKEND_CHANNEL_TOKEN", token)
    worker = build_worker(base64.b64encode(json.dumps({"mode": "application-backend-v1", "profile": "amd-cuda"}).encode()).decode())
    with TestClient(worker, headers={"Authorization": "Bearer " + token}) as client:
        async def request(_client, method, path, **kwargs):
            assert method != "PUT"
            suffix = path.removeprefix("deployment")
            if suffix == "/models":
                return {"model_id": model_id, **kwargs["json"]}
            response = client.request(method, "/scheduler" + suffix, json=kwargs.get("json"))
            assert response.status_code == 200, response.text
            data = response.json()
            return {**data, "weight_transport": "local"} if suffix == "/model-hub" else data

        monkeypatch.setattr(compute, "scheduler", request)
        result = asyncio.run(compute.prepare(None, "deployment", "shared", model_id=model_id))
    assert result["model_id"] == model_id
    assert (tmp_path / "worker" / result["transfer_id"] / "verified.json").is_file()
    assert not (tmp_path / "worker" / result["transfer_id"] / "files").exists()
