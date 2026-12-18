# VOS 语音转写接入 Cohere Transcribe 2.0 (2B Q8_0) 并升级 audio.cpp 至 v0.9.8

在 VOS 语音转写服务中新增 `cohere-transcribe-2.0`（2B 参数、`Q8_0` GGUF，Apache-2.0，14 语种），通过 `audio.cpp` 的 `cohere_asr2` 家族运行，并将 VOS 镜像内置 `audio.cpp` 由 `v0.9.3` 升级至 `v0.9.8-mr3-acemusic`。

## 备选方案与实测对比

在 `tc201`（RTX 4090，4 线程，`language=auto`）沿用 [ADR-0002](0002-qwen3-asr-audiocpp-backend.md) 相同的 100 条中文离线评测集 × 3 轮实测：

| 模型（`audio.cpp` GGUF） | 综合 CER | clean | key | noise | speech | meeting | mixed | 热 RTF | 显存峰值 | 系统 RSS | 无人声误出 | 权重体积 | 综合分 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|
| `qwen3-asr-1.7b-q8` (`v0.9.3`) | 9.35% | 2.36% | 1.07% | 0.00% | 10.38% | 20.13% | 3.21% | 0.020 | 3612 MiB | 880 MiB | 0/10 | 2.30 GiB | 93.85 |
| `qwen3-asr-0.6b-q8` (`v0.9.3`) | 9.80% | 2.70% | 1.07% | 1.56% | 11.32% | 20.13% | 3.79% | 0.016 | 2350 MiB | 810 MiB | 0/10 | 1.07 GiB | 93.52 |
| **`cohere-transcribe-2.0-q8`** (`v0.9.8`) | **10.61%** | 3.04% | **0.53%** | 2.34% | 11.32% | 22.63% | 3.79% | **0.008** | **2944 MiB** | **609 MiB** | **0/10** | **2.20 GiB** | **93.08** |
| `cohere-transcribe-2.0-nano-q8` (`v0.9.8`) | 14.25% | 5.07% | 1.07% | 7.03% | 17.69% | 26.46% | 6.41% | 0.005 | 1146 MiB | 554 MiB | 1/10 | 519 MiB | 89.30 |
| `cohere-transcribe-2.0-nano-bf16` (`v0.9.8`) | 14.30% | 5.07% | 1.07% | 7.03% | 17.69% | 26.79% | 6.12% | 0.004 | 1548 MiB | 634 MiB | 1/10 | 899 MiB | 89.29 |

- **舍弃 `cohere-transcribe-2.0-nano`（Q8_0 与 BF16）**：两者中文 CER 均为 ~14.3%，且在纯音乐无人声样本 `music-097` 上稳定产生英文节奏幻觉（1/10），触发「无人声时输出文字」否决门禁；同时证实 `Q8_0` 相对 `BF16` 无精度损失。
- **舍弃 `sherpa-onnx` 路线**：继续沿用 [ADR-0002](0002-qwen3-asr-audiocpp-backend.md) 的 `audio.cpp` 单文件 GGUF 路线，避免 ONNX 动态 INT8 精度退化与 CUDA 回退问题。
- **采用 `cohere-transcribe-2.0`（2B Q8_0）**：中文 CER 降至 10.61%、0 无人声误出、关键词 CER（0.53%）全场最佳，热 RTF 0.008（约 125× 实时，比 Qwen3-ASR 1.7B 快 2.5×），显存与 RSS 分别比 Qwen3-ASR 1.7B 低 668 MiB 与 271 MiB。

## 关键约束与影响

1. **镜像与编译**：VOS 镜像内置 `audio.cpp` 升级至 `v0.9.8-mr3-acemusic`，发布前须重建全部标准 Profile 镜像。Ubuntu 22.04 CUDA 12.8 devel 的 GCC 11 下 `src/models/yingmusic_singer_plus/denoiser.cpp` 的 `FlowSamplerEulerGraphModule({})` 存在构造重载歧义，在 [Dockerfile.studio](../../docker/Dockerfile.studio) 构建阶段通过 `sed` 改为默认构造。`docker/yovoice-engine.{cpu,cuda}.json` 写入 `v0.9.8`，保持 Go 侧 `parseVersion` 要求的 `vX.Y.Z` 格式。
2. **契约与边界**：
   - 保持默认 `verbatim`（逐字）转写，与 [GLOSSARY.md](../../GLOSSARY.md) 中「逐字准确性」定义一致；不暴露 `transcript_mode`，不新增或改动公开 API 契约。
   - 当前与 `qwen3-asr` 一致，固定传 `return_timestamps=false` 且仅接入主节点 V-Scheduler 调度与输入校准（不扩展跨机远端分节点 [worker_models.py](../../vvoice/worker_models.py)）。`cohere_asr2` 内置 CTC/边界头词级时间戳留待后续按需评估。
   - 不支持热词增强；各目标设备须独立完成实测校准与 V-Scheduler 审批，不复用 SenseVoice 或 Qwen3-ASR 的审批。
