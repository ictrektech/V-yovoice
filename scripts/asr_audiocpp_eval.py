#!/usr/bin/env python3
"""在已启动的 audio.cpp 容器内运行固定清单评测。仅使用标准库。"""

import argparse
import hashlib
import json
import statistics
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(url, timeout):
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return json.load(response)


def post_json(url, payload, timeout):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def inspect_wav(path):
    with wave.open(str(path), "rb") as wav:
        if wav.getframerate() != 16000:
            raise ValueError(f"需要 16 kHz 音频 {path}")
        if wav.getnchannels() != 1:
            raise ValueError(f"需要单声道音频 {path}")
        if wav.getsampwidth() != 2:
            raise ValueError(f"需要 PCM16 音频 {path}")
        frames = wav.getnframes()
        if not 0 < frames <= 20 * 16000:
            raise ValueError(f"音频长度超出 20 秒限制 {path}")
        return frames / 16000


def recognize(base_url, audio_path, options, timeout):
    payload = {
        "model": "index",
        "request": {"audio": str(audio_path), "text": ""},
        "options": options,
    }
    start = time.perf_counter()
    try:
        out = post_json(base_url + "v1/tasks/run", payload, timeout)
        record = {
            "hyp": (out.get("text") or "").strip(),
            "seconds": time.perf_counter() - start,
        }
        if out.get("language"):
            record["language"] = out["language"]
        if out.get("truncated") is not None:
            record["truncated"] = bool(out["truncated"])
        return record
    except Exception as error:
        detail = error.read().decode("utf-8", errors="replace")[:1000] if isinstance(error, urllib.error.HTTPError) else str(error)
        return {
            "hyp": "",
            "seconds": time.perf_counter() - start,
            "error": detail or type(error).__name__,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--audio-prefix", default="")
    parser.add_argument("--base-url", default="http://127.0.0.1:18080/")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--meta", type=Path, required=True)
    parser.add_argument("--launch-epoch", type=float)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=600)
    parser.add_argument("--request-options", default='{"audio_chunk_mode":"none","return_timestamps":false}')
    parser.add_argument("--ids", help="仅运行逗号分隔的样本 ID，用于快速验证")
    args = parser.parse_args()
    if not args.base_url.endswith("/"):
        parser.error("--base-url 必须以 / 结尾")

    manifest_path = args.manifest.resolve()
    manifest_digest = digest(manifest_path)
    rows = json.loads(manifest_path.read_text())
    if not rows or len({row["id"] for row in rows}) != len(rows):
        raise ValueError("清单为空或 ID 重复")
    if args.ids:
        wanted = {item.strip() for item in args.ids.split(",") if item.strip()}
        rows = [row for row in rows if row["id"] in wanted]
        if not rows:
            parser.error("--ids 未匹配任何样本")

    audio_paths = []
    for row in rows:
        path = manifest_path.parent / row["wav"]
        if digest(path) != row["sha256"]:
            raise ValueError(f"音频校验失败 {path}")
        row["duration"] = inspect_wav(path)
        row["runs"] = []
        audio_paths.append(Path(args.audio_prefix) / row["wav"])

    health = None
    health_deadline = time.monotonic() + 600
    while health is None:
        try:
            health = read_json(args.base_url + "health", timeout=2)
        except Exception:
            if time.monotonic() >= health_deadline:
                raise TimeoutError("等待 audio.cpp 健康接口超时")
            time.sleep(0.1)

    meta = json.loads(args.meta.read_text())
    request_options = json.loads(args.request_options)
    result = dict(meta)
    result.update(
        model=args.model,
        manifest=manifest_digest,
        health=health,
        request_options=request_options,
        rows=rows,
    )
    request_log = args.output.with_suffix(".requests.jsonl")

    def record_request(round_index, row, record):
        item = {
            "round": round_index,
            "id": row["id"],
            **record,
        }
        with request_log.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")

    request_log.write_text("", encoding="utf-8")
    cold_index = next(i for i, row in enumerate(rows) if row["ref"])
    cold_row = rows[cold_index]
    cold_record = recognize(
        args.base_url, audio_paths[cold_index], request_options, args.timeout
    )
    record_request(-1, cold_row, cold_record)
    result["cold_request_seconds"] = cold_record["seconds"]
    result["cold_result"] = cold_record
    if args.launch_epoch:
        result["cold_seconds"] = time.time() - args.launch_epoch
    else:
        result["cold_seconds"] = cold_record["seconds"]
    print(
        f'{args.model} cold {result["cold_seconds"]:.3f}s '
        f'{cold_record.get("hyp", "")[:40]}',
        flush=True,
    )

    durations = sum(row["duration"] for row in rows)
    rtfs = []
    for round_index in range(args.rounds):
        for row, audio_path in zip(rows, audio_paths):
            record = recognize(args.base_url, audio_path, request_options, args.timeout)
            row["runs"].append(record)
            record_request(round_index, row, record)
        rtfs.append(
            sum(row["runs"][-1]["seconds"] for row in rows) / durations
        )
        print(f"{args.model} round {round_index + 1} RTF {rtfs[-1]:.3f}", flush=True)
    result.update(rtf=statistics.median(rtfs), rtfs=rtfs)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
