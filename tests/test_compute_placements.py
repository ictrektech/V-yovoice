"""验证 /api/v1/compute/placements 返回全部运行中远端算力节点及准备状态。"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace

from vvoice import compute
from vvoice.dialogue import Identity
from vvoice.worker import MODE
from vvoice.worker_weights import write_json


def test_placements_exposes_running_nodes_even_without_registered_workbench_models(monkeypatch, tmp_path):
    dep_id = "a" * 32
    monkeypatch.setattr(compute, "settings", replace(compute.settings, data_dir=tmp_path, app_id="com.ictrek.v-voice"))

    # 写入一条活跃的远端工作台模型准备记录（模拟正在向 tc35 同步 Qwen3-TTS）。
    prep_path = compute.preparation_path(dep_id, "audiocpp-qwen3-tts-customvoice-q8")
    prep_path.parent.mkdir(parents=True, exist_ok=True)
    write_json(prep_path, {
        "model_id": "audiocpp-qwen3-tts-customvoice-q8",
        "weight_mode": "auto",
        "weight_source": "copy",
        "state": "preparing",
        "phase": "transfer",
        "received_bytes": 1024,
        "total_bytes": 4096,
        "error": None,
    })
    dummy_task = object()
    monkeypatch.setitem(compute._preparations, (dep_id, "audiocpp-qwen3-tts-customvoice-q8"), dummy_task)

    @asynccontextmanager
    async def fake_client():
        yield object()

    async def fake_scheduler(_conn, method, path, **_kwargs):
        if path == "backend-deployments":
            return {
                "items": [
                    {
                        "id": dep_id,
                        "app_id": "com.ictrek.v-voice",
                        "state": "running",
                        "target_kind": "ssh",
                        "target_id": "01M8XKTS02XFTGJF7JT4FG37P7",
                        "config": {"mode": MODE, "profile": "jetson-thor"},
                    }
                ]
            }
        if path == f"backend-deployments/{dep_id}/models":
            # 远端节点目前仅登记了 voice.transcribe，尚未登记任何 voice.workbench 模型。
            return {
                "items": [
                    {
                        "deployment_id": dep_id,
                        "executor_id": "app-remote-1",
                        "node_id": "tc35-voice-preflight",
                        "model_id": "sensevoice-int8",
                        "profile": "jetson-thor",
                        "task_type": "voice.transcribe",
                    }
                ]
            }
        if path == "managed-nodes":
            return {"items": [{"id": "01M8XKTS02XFTGJF7JT4FG37P7", "name": "tc35"}], "cluster_nodes": []}
        raise AssertionError(f"Unexpected scheduler path: {method} {path}")

    monkeypatch.setattr(compute, "client", fake_client)
    monkeypatch.setattr(compute, "scheduler", fake_scheduler)

    admin_res = asyncio.run(compute.placements("voice.workbench", Identity(subject="admin", role="system_admin")))
    assert admin_res["items"] == []
    assert admin_res["can_force_admission"] is True
    assert len(admin_res["nodes"]) == 1
    node = admin_res["nodes"][0]
    assert node["deployment_id"] == dep_id
    assert node["node_id"] == "tc35-voice-preflight"
    assert node["node_name"] == "tc35"
    assert node["profile"] == "jetson-thor"
    assert node["ready_models"] == []
    assert node["can_prepare"] is True
    assert len(node["preparations"]) == 1
    assert node["preparations"][0]["model_id"] == "audiocpp-qwen3-tts-customvoice-q8"
    assert node["preparations"][0]["state"] == "preparing"
    assert node["preparations"][0]["received_bytes"] == 1024

    user_res = asyncio.run(compute.placements("voice.workbench", Identity(subject="alice", role="user")))
    assert user_res["can_force_admission"] is False
    assert user_res["nodes"][0]["can_prepare"] is False
