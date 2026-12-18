# audio.cpp ASR 离线评测

用于在同一份固定测试集上对比 sherpa-onnx ONNX 与 audio.cpp GGUF，数据格式与评分规则沿用 [`asr-quick.md`](asr-quick.md)。每个模型使用独立临时容器，不修改正式产品推理路径。

## 入口

- `scripts/asr_audiocpp_run.sh`：主机端启动 audio.cpp CUDA 容器、采样实际推理进程的显存与 RSS、保存日志并确认退出后释放 GPU。
- `scripts/asr_audiocpp_eval.py`：容器内通过 `/v1/tasks/run` 执行冷启动首条、随后多轮识别，输出与 `asr_offline.py` 兼容的 JSON。
- `scripts/asr_audiocpp_report.py`：读取 sherpa-onnx 基线、GGUF 结果和对齐模型探针，生成四模型对照表、异常样本对照、逐条回听 HTML 与 `summary.json`。
- `scripts/asr_quick_score.py`：按现有规则评分；每个结果保留自身的镜像、GPU、运行时与权重元数据，不再被当前目录元数据覆盖。

## 准备

在专用 Linux NVIDIA 主机同步 `apps/V-yovoice` 到 `~/dev/repos/V-yovoice`，创建独立工作目录并放入：

```text
<work>/out/set/manifest.json
<work>/out/set/*.wav
<work>/weights/<模型相对路径>.gguf
<work>/weights/SHA256SUMS
```

清单摘要必须与固定测试集一致，权重按 `internal/catalog/catalog.json` 校验 SHA256。`asr_audiocpp_run.sh` 默认使用 `IMAGE=swr.cn-southwest-2.myhuaweicloud.com/ictrek/v-voice:amd_cu128_0.0.54`，该镜像内置 `audio.cpp v0.9.3` CUDA 运行时和 `/opt/vvoice/audiocpp/audiocpp_server`；可用 `IMAGE` 指定其他兼容镜像。脚本会校验权重文件、检查实际 `nvidia-smi` 进程显存与 `/health` 后端，并在启动下一模型前确认容器进程已释放。

## 运行

在主机执行，未设置的环境变量使用默认值：

```bash
cd ~/dev/repos/V-yovoice
work="$HOME/dev/build/V-yovoice/asr-eval/<时间>/tc201/audio-cpp"

ROUNDS=3 THREADS=4 bash scripts/asr_audiocpp_run.sh \
  "$work" qwen3-asr-0.6b-q8 qwen3-asr-0.6b-q8 \
  Qwen3-ASR-0.6B-GGUF/qwen3-asr-0.6b-q8_0.gguf

ROUNDS=3 THREADS=4 bash scripts/asr_audiocpp_run.sh \
  "$work" qwen3-asr-1.7b-q8 qwen3-asr-1.7b-q8 \
  Qwen3-ASR-1.7B-GGUF/qwen3-asr-1.7b-q8_0.gguf
```

快速验证异常样本：

```bash
IDS='clean-000,meeting-042,speech-048,speech-057,speech-065,mixed-083' ROUNDS=1 \
  bash scripts/asr_audiocpp_run.sh "$work" smoke-0.6b qwen3-asr-0.6b-q8 \
  Qwen3-ASR-0.6B-GGUF/qwen3-asr-0.6b-q8_0.gguf
```

核实 `Engine.Recognize` 在关闭时间戳但配置对齐模型时的资源占用，传第五个参数：

```bash
ROUNDS=1 bash scripts/asr_audiocpp_run.sh \
  "$work" qwen3-asr-0.6b-q8-aligner qwen3-asr-0.6b-q8 \
  Qwen3-ASR-0.6B-GGUF/qwen3-asr-0.6b-q8_0.gguf \
  Qwen3-ForcedAligner-0.6B-GGUF/qwen3-forced-aligner-0.6b-q8_0.gguf
```

默认请求参数为 `audio_chunk_mode=none`、`return_timestamps=false`、语言自动、无热词，`max_tokens` 留给模型默认值。可用 `REQUEST_OPTIONS` 覆盖，但应在结果中记录差异。

## 评分与报告

准备评分依赖（可复用现有快测目录的 `deps/`）后执行：

```bash
cd ~/dev/repos/V-yovoice/scripts
export PYTHONPATH="$HOME/dev/build/V-yovoice/quick-asr-1216/deps"
python3 asr_quick_score.py "$work/out" \
  qwen3-asr-0.6b qwen3-asr-0.6b-q8 qwen3-asr-1.7b qwen3-asr-1.7b-q8
python3 asr_audiocpp_report.py --out "$work/out" \
  --baseline "$work/baseline-sherpa/results.json" \
  --gguf "$work/out/qwen3-asr-0.6b-q8.json" "$work/out/qwen3-asr-1.7b-q8.json" \
  --probes "$work/out/qwen3-asr-0.6b-q8-aligner.json" "$work/out/qwen3-asr-1.7b-q8-aligner.json"
```

结果位于 `$work/out/report.html`、`summary.json`、`results.json`、各模型 `.json`、`.log`、`.vram`、`.rss`、`.requests.jsonl`，容器配置与采样在 `$work/runs/<label>/`。报告中的音频通过相对路径 `set/` 回听，移动报告时一并保留 `out/set/`。
