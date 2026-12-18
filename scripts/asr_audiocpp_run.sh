#!/usr/bin/env bash
# 在 Linux NVIDIA 主机上用独立容器运行 audio.cpp 固定清单评测。
set -euo pipefail

if (( $# < 4 || $# > 5 )); then
    echo "用法: $0 <work> <label> <model-id> <main-gguf> [aligner-gguf]" >&2
    exit 2
fi

root=$(cd "$(dirname "$0")/.." && pwd)
work=$(realpath "$1")
label=$2
model_id=$3
main_gguf=$4
aligner_gguf=${5:-}
image=${IMAGE:-swr.cn-southwest-2.myhuaweicloud.com/ictrek/v-voice:amd_cu128_0.0.54}
family=${FAMILY:-qwen3_asr}
rounds=${ROUNDS:-3}
threads=${THREADS:-4}
port=${PORT:-18080}
timeout=${TIMEOUT:-600}
request_options=${REQUEST_OPTIONS:-'{"audio_chunk_mode":"none","return_timestamps":false}'}
ids=${IDS:-}
name="asr-audiocpp-${label//[^a-zA-Z0-9_.-]/-}-$$"
run_dir="$work/runs/$label"
sample_file="$run_dir/samples.csv"

[[ "$label" =~ ^[a-zA-Z0-9._-]+$ ]] || { echo "label 含非法字符" >&2; exit 2; }
test -f "$work/out/set/manifest.json"
test -f "$work/weights/$main_gguf"
if [[ -n "$aligner_gguf" ]]; then
    test -f "$work/weights/$aligner_gguf"
fi
mkdir -p "$run_dir" "$work/out"
[[ ! -e "$sample_file" ]] || { echo "采样文件已存在: $sample_file" >&2; exit 1; }

docker image inspect "$image" --format '{{.Id}}' > "$run_dir/image.txt"
engine_json=$(docker run --rm --network none --entrypoint cat "$image" /opt/vvoice/audiocpp/yovoice-engine.json)
printf '%s\n' "$engine_json" > "$run_dir/engine.json"
gpu=$(nvidia-smi -i 0 --query-gpu=name,driver_version --format=csv,noheader | head -1)
nvidia-smi -i 0 --query-compute-apps=pid,process_name,used_memory --format=csv,noheader > "$run_dir/gpu-before.txt"

python3 - "$run_dir" "$port" "$threads" "$main_gguf" "$aligner_gguf" "$family" <<'PY'
import json
import sys
from pathlib import Path

run_dir = Path(sys.argv[1])
port = int(sys.argv[2])
threads = int(sys.argv[3])
main_gguf = sys.argv[4]
aligner_gguf = sys.argv[5]
family = sys.argv[6]
session_options = {}
if aligner_gguf:
    session_options["qwen3_asr.forced_aligner_path"] = "/models/" + aligner_gguf
entry = {
    "id": "index",
    "family": family,
    "path": "/models/" + main_gguf,
    "task": "asr",
    "mode": "offline",
    "session_options": session_options,
}
config = {
    "host": "127.0.0.1",
    "port": port,
    "backend": "cuda",
    "device": 0,
    "threads": threads,
    "lazy_load": True,
    "max_loaded_models": 1,
    "idle_unload_ms": 300000,
    "log_request_body": False,
    "max_request_body_bytes": 1048576,
    "models": [entry],
}
(run_dir / "server.json").write_text(json.dumps(config, indent=2) + "\n")
PY

python3 - "$work" "$run_dir" "$image" "$gpu" "$model_id" "$label" "$main_gguf" "$aligner_gguf" "$threads" "$rounds" "$request_options" <<'PY'
import hashlib
import json
import sys
import time
from pathlib import Path

(
    work_arg,
    run_dir_arg,
    image,
    gpu,
    model_id,
    label,
    main_gguf,
    aligner_gguf,
    threads,
    rounds,
    request_options,
) = sys.argv[1:]
work = Path(work_arg)
run_dir = Path(run_dir_arg)
weights_root = work / "weights"


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


files = []
for rel in [main_gguf] + ([aligner_gguf] if aligner_gguf else []):
    path = weights_root / rel
    files.append({"path": rel, "size": path.stat().st_size, "sha256": sha256(path)})
engine_runtime = json.loads((run_dir / "engine.json").read_text())
meta = {
    "model": label,
    "modelId": model_id,
    "engine": "audio.cpp",
    "engineVersion": engine_runtime.get("version", "unknown"),
    "engineRuntime": engine_runtime,
    "provider": "cuda",
    "backend": "cuda",
    "image": image,
    "imageId": (run_dir / "image.txt").read_text().strip(),
    "gpu": gpu,
    "gpuDevice": 0,
    "threads": int(threads),
    "rounds": int(rounds),
    "aligner": aligner_gguf or None,
    "alignerConfigured": bool(aligner_gguf),
    "weights": files[0]["sha256"],
    "weightFiles": files,
    "audioChunkMode": "none",
    "language": "auto",
    "hotwords": False,
    "returnTimestamps": False,
    "maxTokens": "checkpoint default (512 when absent)",
    "requestOptions": json.loads(request_options),
    "startedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    "serverConfig": json.loads((run_dir / "server.json").read_text()),
}
(run_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
PY

t0=$(python3 -c 'import time; print(time.time())')
docker run -d --name "$name" --gpus device=0 --network none -u "$(id -u):$(id -g)" \
    --entrypoint /opt/vvoice/audiocpp/audiocpp_server \
    -v "$work/out/set:/eval/set:ro" \
    -v "$work/weights:/models:ro" \
    -v "$run_dir:/eval:rw" \
    -v "$work/out:/out:rw" \
    -v "$root/scripts:/src/scripts:ro" \
    -w /opt/vvoice/audiocpp "$image" --config /eval/server.json --no-ui > "$run_dir/container-id.txt"

stopfile="$run_dir/sampler.stop"
: > "$sample_file"
(
    while [[ ! -e "$stopfile" ]]; do
        pid=$(docker inspect --format '{{.State.Pid}}' "$name" 2>/dev/null || echo 0)
        rss=0
        vram=0
        if [[ "$pid" =~ ^[1-9][0-9]*$ ]] && [[ -r "/proc/$pid/status" ]]; then
            rss=$(awk '/^VmRSS:/ {print $2}' "/proc/$pid/status" 2>/dev/null || echo 0)
            vram=$(nvidia-smi -i 0 --query-compute-apps=pid,used_memory --format=csv,noheader,nounits 2>/dev/null |
                awk -F, -v p="$pid" '{gsub(/ /,"",$1); gsub(/ /,"",$2); if ($1==p) s+=$2} END {print s+0}')
        fi
        printf '%s,%s,%s,%s\n' "$(date +%s.%N)" "$pid" "$rss" "$vram" >> "$sample_file"
        sleep 0.1
    done
) &
sampler_pid=$!

cleanup() {
    touch "$stopfile" 2>/dev/null || true
    wait "$sampler_pid" 2>/dev/null || true
    docker stop -t 20 "$name" >/dev/null 2>&1 || docker rm -f "$name" >/dev/null 2>&1 || true
}
trap cleanup EXIT

ids_args=()
if [[ -n "$ids" ]]; then
    ids_args=(--ids "$ids")
fi
docker exec "$name" python3 /src/scripts/asr_audiocpp_eval.py \
    --model "$label" --manifest /eval/set/manifest.json --audio-prefix /eval/set \
    --base-url "http://127.0.0.1:${port}/" --output "/out/${label}.json" \
    --meta /eval/meta.json --launch-epoch "$t0" --rounds "$rounds" \
    --timeout "$timeout" --request-options "$request_options" "${ids_args[@]}" \
    > "$work/out/$label.progress" 2>&1

touch "$stopfile"
wait "$sampler_pid"

pid=$(docker inspect --format '{{.State.Pid}}' "$name" 2>/dev/null || echo 0)
docker stop -t 20 "$name" >/dev/null 2>&1 || docker rm -f "$name" >/dev/null 2>&1 || true
docker logs "$name" > "$work/out/$label.log" 2>&1 || true
docker rm "$name" >/dev/null 2>&1 || true
nvidia-smi -i 0 --query-compute-apps=pid,process_name,used_memory --format=csv,noheader > "$run_dir/gpu-after.txt"
{
    echo "stopped_pid=$pid"
    echo "pid_present_after_stop=$(awk -F, -v p="$pid" '{gsub(/ /,"",$1); if ($1==p) n++} END {print n+0}' "$run_dir/gpu-after.txt")"
} > "$run_dir/release-check.txt"

awk -F, '{gsub(/ /,"",$3); if ($3+0>0) print $3/1024}' "$sample_file" > "$work/out/$label.rss"
awk -F, '{gsub(/ /,"",$4); if ($4+0>0) print $4}' "$sample_file" > "$work/out/$label.vram"
python3 - "$work/out/$label.json" "$work/out/$label.rss" "$work/out/$label.vram" "$run_dir" <<'PY'
import json
import sys
from pathlib import Path

result_path = Path(sys.argv[1])
rss_path = Path(sys.argv[2])
vram_path = Path(sys.argv[3])
run_dir = Path(sys.argv[4])
data = json.loads(result_path.read_text())
rss = [float(v) for v in rss_path.read_text().split()]
vram = [int(v) for v in vram_path.read_text().split()]
data["peak_rss_mib"] = max(rss, default=0.0)
data["vram"] = max(vram, default=0)
data["backend_verified"] = data.get("health", {}).get("backend") == "cuda" and data["vram"] > 0
data["release_check"] = (run_dir / "release-check.txt").read_text().strip()
data["sampler"] = {
    "rss_mib_peak": data["peak_rss_mib"],
    "vram_mib_peak": data["vram"],
    "vram_samples": len(vram),
}
result_path.write_text(json.dumps(data, ensure_ascii=False, indent=2))
if not data["backend_verified"]:
    raise SystemExit("未能通过健康接口与 nvidia-smi 同时确认 CUDA 推理")
PY

rm -f "$stopfile"
trap - EXIT
tail -3 "$work/out/$label.progress"
