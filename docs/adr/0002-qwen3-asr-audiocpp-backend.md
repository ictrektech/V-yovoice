# Qwen3-ASR 1.7B 与 0.6B 切换至 audio.cpp (GGUF Q8_0) 推理后端

## 背景与根因

在 100 条固定中文离线评测集（[asr-quick.md](../asr-quick.md)）中，`qwen3-asr-1.7b`（`sherpa-onnx` 1.13.8 + 第三方 ONNX 动态 INT8 权重）综合 CER 高达 53.76%，并稳定复现以下异常：90 条有声样本中 7 条规范化后为空、8 条泄漏 `language Chinese<asr_text>` 前缀、多条整句幻觉与循环重复截断。

通过控制变量实验（`tc201` RTX 4090，对比官方 BF16 vLLM、上游未量化 FP32 ONNX、混合精度 ONNX、CPU/CUDA 与语言/长度参数）证实：

1. **根本原因在于 `decoder.int8.onnx` 的动态 UINT8 量化**（`DynamicQuantizeLinear` + `MatMulInteger`）：
   - 官方 BF16 vLLM 与上游未量化 FP32 ONNX 均能正常转写全部异常样本；
   - `encoder.int8.onnx + decoder.onnx (FP32)` 在 100 条×3 轮评测中综合 CER 降至 8.94%，零空输出、零幻觉、零循环，排除了编码器量化与特征前端问题；
   - 仅将解码器换回 `decoder.int8.onnx` 即立即复现全部崩溃；固定 `language=Chinese` 或将 `max_new_tokens` 提至 1024 均无法修复。
2. **前缀泄漏次因**：`decoder.int8.onnx` 首 token 输出带前导空格的 `' language'`，触发 `sherpa-onnx` `prefix_text.rfind("language ", 0) == 0` 严格前缀匹配失效；已在 [transcript.py](../../vvoice/transcript.py) 增加前导 `<asr_text>` 兜底剥离。
3. **显存峰值异常原因**：`MatMulInteger` / `DynamicQuantizeLinear` 在 ONNX Runtime CUDA EP 下回退至 CPU 执行，GPU 上仅体现相同的 CUDA EP Arena（3564 MiB），实际权重驻留系统内存。

## 备选方案与实测对比

同一 100 条×3 轮测试集（`tc201`，RTX 4090，4 线程，`auto` 语言）：

| 方案 | 综合 CER | 热 RTF | 显存峰值 | 系统 RSS | 权重体积 |
|---|---:|---:|---:|---:|---|
| 原 `sherpa-onnx` 1.7B INT8 | 53.76% | 0.262 | 3564 MiB | 3749 MiB | 2.3 GB |
| `sherpa-onnx` (`enc_int8 + dec_fp32`) | 8.94% | 0.091 | 10744 MiB | 2328 MiB | 8.46 GB |
| `sherpa-onnx` (`enc_int8 + dec_q8` MatMulNBits) | **8.84%** | 0.079 | 5630 MiB | 2155 MiB | 3.26 GB |
| **`audio.cpp v0.9.3` (`1.7b-q8_0.gguf`)** | 9.25% | **0.0201** | **3612 MiB** | **880 MiB** | **2.47 GB** |
| 原 `sherpa-onnx` 0.6B INT8 | 10.01% | 0.1476 | 3564 MiB | 2248 MiB | ~1.0 GB |
| **`audio.cpp v0.9.3` (`0.6b-q8_0.gguf`)** | **9.75%** | **0.0156** | **2350 MiB** | **810 MiB** | **1.15 GB** |

同套 100 条×3 轮测试集在边缘端（`tc207`，Jetson Orin NX 16GB、`v-voice:l4t_0.0.54`、4 线程、`auto` 语言，统一内存以进程总 RSS 计）的 `0.6B` 实测对照如下：

| 方案（Jetson Orin NX） | 综合 CER | 普通话 CER | 有声空白 | 冷启动 | 热 RTF | 进程总 RSS | 综合分 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 原 `sherpa-onnx` 0.6B INT8 | 11.17% | 9.46% | 1 | 10.69s | 0.4728 | 2569.2 MiB | 85.01 |
| **`audio.cpp v0.9.3` (`0.6b-q8_0.gguf`)** | **10.01%** | **2.70%** | **0** | **2.89s** | **0.1289** | **896.6 MiB** | **91.21** |

## 决策

1. **统一将 `qwen3-asr-1.7b` 与 `qwen3-asr-0.6b` 切换至 `audio.cpp` 后端**（GGUF `Q8_0` 仅权重量化，来自 `vivibit/v-voice-audiocpp-gguf`），替代 `sherpa-onnx` ONNX 权重。
   - 仅权重量化保留浮点激活精度，彻底消除 1.7B 解码崩溃；
   - 相比 ONNX `MatMulNBits Q8` 方案，`audio.cpp` 速度快 3.9×（1.7B RTF 0.0201 vs 0.079）、显存少 ~2 GiB（3612 vs 5630 MiB）、RSS 减半以上且为单文件 GGUF，更适合 Jetson 等统一内存设备；
   - `0.6B` 一并切换可统一 Qwen3-ASR 推理链路；在 x86 上提速 9.5×、省显存 ~1.2 GiB，在 Jetson Orin NX 上提速 3.7×（RTF 0.4728→0.1289）、总内存省 65%（2569.2→896.6 MiB）并消除了普通话 CER 劣化与有声空白。
2. **运行时接入方式**：在 [audiocpp.py](../../vvoice/audiocpp.py) 实现 `AudioCppRecognizer`，由 `RuntimeRegistry` 按需拉起与卸载本地 `audiocpp_server` 子进程，保持现有 `vvoice.runtime.transcribe` 接口与模型键名不变。

## 运行边界与后续优化空间

- **长音频切分**：当前保持由 Python 侧 VAD（`needs_split` / `_speech_segments`）切段，向 `audiocpp_server` 固定传入 `audio_chunk_mode="none"` 与 `return_timestamps=false`。
- **对齐模型显存开销**：实测在 `audiocpp_server` 会话加载 `forced_aligner` 会额外占用 ~1082 MiB 显存，即使未请求时间戳亦然；因此默认不随 ASR 会话常驻加载。
- **后续讨论方向**：长音频切分策略、多并发请求调度以及按需外置对齐的衔接方式仍有进一步优化空间，后续单独评估。
- **Jetson 独立容器复测提示**：在 L4T 主机以 `--runtime nvidia` 启动独立容器运行 `audiocpp_server` 时，需同时注入 `NVIDIA_VISIBLE_DEVICES=all` 与 `NVIDIA_DRIVER_CAPABILITIES=compute,utility` 以挂载 `libcuda.so.1`（VOS 生产容器已默认配置）。
- **SenseVoice Small 评估结论（不切换）**：在 `tc201` 同套 100 条×3 轮评测中，`audio.cpp`（`sense_asr` Q8，关闭内置 VAD）虽更快（RTF 0.0037 vs 0.029，显存 828 vs 920 MiB），但综合 CER 略差（11.22% vs 10.56%），且 10 条无语音/纯音乐样本仍全部误报，故 `sensevoice-int8` 保留在 `sherpa-onnx` 不做迁移。

相关评测基线与复现步骤见 [asr-quick.md](../asr-quick.md) 与 [asr-audiocpp.md](../asr-audiocpp.md)。
