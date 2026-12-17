#!/usr/bin/env bash
# 在 Linux NVIDIA 主机上运行。每个模型使用独立的临时进程和只读权重。
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
work=$(realpath "$1")
image=${IMAGE:-v-voice:amd_cu128_0.0.54}
shift
if (( $# == 0 )); then
    set -- sensevoice-int8 qwen3-asr-0.6b qwen3-asr-1.7b
fi
cd "$work"
test -f out/set/manifest.json
test -f hub/quick.json || { echo "请先运行 asr_quick_prepare.py" >&2; exit 1; }
docker image inspect "$image" --format '{{.Id}}' > out/image.txt
nvidia-smi -i 0 --query-gpu=name,driver_version --format=csv > out/gpu.txt
for model in "$@"; do
    [[ "$model" =~ ^[a-zA-Z0-9._-]+$ ]] || exit 2
    name="asr-quick-$$"
    docker run --rm --name "$name" --gpus device=0 --network none -u "$(id -u):$(id -g)" \
        -e PYTHONPATH=/src -e VVOICE_NUM_THREADS=4 -e VVOICE_PROVIDER=cuda \
        -e PYTHONDONTWRITEBYTECODE=1 -e VVOICE_CATALOG_PATH=/modelhub/quick.json \
        -v "$root/vvoice:/src/vvoice:ro" -v "$root/catalog:/src/catalog:ro" \
        -v "$root/scripts:/src/scripts:ro" -w /src -v "$work/hub:/modelhub:ro" \
        -v "$work/out:/out" --entrypoint python3 "$image" scripts/asr_offline.py \
        "$model" /out/set/manifest.json "/out/$model.json" > "out/$model.log" 2>&1 &
    job=$!
    pid=0
    while kill -0 "$job" 2>/dev/null; do
        if [[ ! "$pid" =~ ^[1-9][0-9]*$ ]]; then
            pid=$(docker container inspect --format '{{.State.Pid}}' "$name" 2>/dev/null) || pid=0
        else
            nvidia-smi -i 0 --query-compute-apps=pid,used_memory --format=csv,noheader,nounits |
                awk -F, -v p="$pid" '$1 == p {print $2+0}'
        fi
        sleep 0.2
    done > "out/$model.vram"
    wait "$job"
    tail -3 "out/$model.log"
done
