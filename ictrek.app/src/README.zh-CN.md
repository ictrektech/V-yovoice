# V-Voice

从旧版升级时，保留应用存储并重新选择安装 Profile。`amd` 选 `amd-cpu`，`arm` 选 `arm-cpu`，`l4t` 选 `jetson-orin`。`thor` 按设备选 `jetson-thor` 或 `dgx-spark`。设备只有旧的 `thor-spark` 标识时选择 `jetson-thor`。API 升级在 `profiles` 中显式传入新 ID。回退时选旧版本对应的 Profile。模型调用 API 保持一致。

打开「模型与节点 → 节点部署管理」，选择「目标节点」后点击「部署后端」（已有部署时通过右上角「部署新节点」展开部署卡片）。「高级选项」显示目标节点的镜像和可选的 CPU、内存上限。节点卡片头部直接展示运行状态、硬件 Profile 与权重策略：NFS 节点会自动登记主节点已校验且目标节点可读取的模型版本；目标节点使用独立 Model Hub 时，选择模型后点击「在此节点下载并登记」；复制模式先在下方按需展开的「本机模型」清单检查或安装主节点模型，再在目标节点下点击「准备并登记模型」。语音转写页可通过「执行节点」选择主节点或分节点。远端识别会先在主节点转成 16 kHz 单声道，并按目标模型的时长和字节限制分段后逐段提交；超出限制时返回可读提示。支持的模型和接口字段见「API 文档」。「工作台执行节点」用于配音、音乐和音效生成、字幕逐句重做、角色试听、歌词对齐、扒谱、出谱及编曲渲染和试听。先在同一个分节点登记任务所需的全部模型，完成后核对实际执行节点。语音合成、声纹识别和热词管理仍保留在服务端 API 与独立服务控制台，不再显示在工作台侧栏中。

如果「选择节点」置灰，查看同一面板的说明。尚未登记节点时，去 V-Scheduler 的「节点管理 → SSH 算力节点」添加。SSH 出错时检查凭据或网络，再重新扫描。缺少兼容镜像时选择当前 V-Voice 安装包支持的 Profile。目标节点的模型登记后，即可在语音转写页选择该节点。接口字段见应用内「API 文档 → 在指定节点执行语音与声纹模型」。

工作台采用 ONNX 与 audio.cpp GGUF 后端，不再安装 PyTorch 运行时。
移除四个仅支持 PyTorch 的音乐模型及独立配乐页面/API；GGUF 音乐生成、语音、
声音克隆和编曲继续保留。已安装模型文件、作品和音频不删除。
各功能页面的「准备模型」按钮可原地下载、暂停或继续准备对应模型，
仍统一通过 V-Scheduler / ModelScope 管理，无需离开当前页面寻找模型。

V-Voice 保留基于 ONNX 的公共 ASR / 流式 ASR / TTS / 声纹服务。模型由 V-Scheduler 内置模型仓库安装并由所有用户共享；其统一网关通过发现接口接入公共能力，无需独立安装 Model Hub 或 V-Router。

## 实时对话

AMD CUDA、Jetson / L4T 与 Thor profile 提供 Haru 中英文全双工实时对话。可选择“轻松聊天”“语言练习”“面试练习”三种固定角色；模型首次使用时由 V-Scheduler 下载并按需加载，同一设备同时只能进行一场对话。默认通话上限 180 秒，挂断后模型按设置热保留，空闲到期自动卸载并释放许可。

首次会话需要麦克风授权。请使用耳机，避免模型听到自己的扬声器输出而形成自问自答。实时对话会按 profile 的 CUDA 架构构建 speech.cpp worker；AMD CPU、ARM CPU 和通用 ARM CUDA 等纯 CPU 或未适配 profile 不显示该入口。

新增 `seaco-paraformer-zh`，模型源为 `vivibit/v-voice-seaco-paraformer-zh-int8`。
SeACo 在所有 profile 上使用 CPU ONNX Runtime，支持中文整句转写与神经热词，
复用请求热词、UTF-8 文件和已保存热词集；每条热词去除空格后最多 10 字符。
不需增强分数；不支持翻译、流式和词时间戳。原 `paraformer-zh` 保留。

宿主机 OpenAI 兼容接口：`http://<VOS-IP>:22700/v1`。

模型在首次推理请求时热加载，默认最多常驻 2 个推理实例。默认全局并发推理为 2、
单模型 key 并发为 2，超出的请求会排队；可在安装配置中调整常驻数和两个并发上限。
页头「关于」按钮展示应用版本（由安装包 `APP_VERSION` 环境变量注入）、运行
profile 与推理 provider；热词页可对固化热词集增删改查并导出模型格式，声纹页
支持声纹注册、1:N 归属识别与 1:1 验证，TTS 合成结果可直接下载。

## 流式识别

`zipformer-zh-streaming`、`zipformer-en-streaming` 支持音频流式输入与实时识别：

```bash
# HTTP 分块：边传边解码，结束返回最终转写
curl 'http://<VOS-IP>:22700/v1/audio/streaming/transcriptions?model=zipformer-zh-streaming&format=pcm' \
  --header 'Transfer-Encoding: chunked' --data-binary @audio.pcm

# WebSocket：二进制 PCM 帧增量返回 partial，发送 {"type":"finish"} 后返回 final
# ws://<VOS-IP>:22700/v1/audio/streaming/ws?model=zipformer-en-streaming
```

## 声纹识别

`speaker-campplus-zh-en`（中英）提供声纹能力：管理面 `POST /api/v1/speakers`
注册声纹（名称 + 音频，建议 ≥10 秒），public 面 `POST
/v1/audio/speakers/identify` 做 1:N 归属、`POST /v1/audio/speakers/verify` 做
1:1 验证、`GET /v1/audio/speakers` 列出声纹库；余弦相似度阈值默认 0.6。声纹注册一次即持久化（应用存储 `data/speakers.json`），永久可比对。

组合模式（边转写边声纹）：转写接口与流式接口均可带可选 `speaker_model`
（及 `speaker_threshold`），同一段音频在转写的同时完成归属比对，`verbose_json`
/ 流式最终响应附带 `speaker` 块；缺省该参数时与 OpenAI 完全兼容：

```bash
curl 'http://<VOS-IP>:22700/v1/audio/transcriptions' \
  -F file=@sample.wav -F model=sensevoice-int8 \
  -F speaker_model=speaker-campplus-zh-en -F response_format=verbose_json
```

## 热词 ASR API

Qwen3-ASR（0.6B / 1.7B）、`zipformer-en` 与两个流式 Zipformer 支持热词：
`hotwords` 一次性文本、`hotwords_file` UTF-8 文件、`hotwords_set` 已保存热词集
（可重复），三者在服务端合并去重；最多 64 个、合计 4096 UTF-8 bytes。Zipformer
系还支持 `0..10` 的 `hotwords_score`（默认 `1.5`）。固化热词集经
`/api/v1/hotwords` 增删改查，上传热词表后服务端自动后台转化为
`text` / `qwen3` / `zipformer` 三种模型格式。

```bash
curl 'http://<VOS-IP>:22700/v1/audio/transcriptions' \
  -F file=@sample.wav -F model=qwen3-asr-0.6b \
  -F 'hotwords=华为,昇腾,V-Voice' -F hotwords_set=hw_1a2b3c4d \
  -F language=zh -F response_format=verbose_json
```

SenseVoice、Paraformer、Zipformer 的 `verbose_json` 包含 OpenAI 风格
`words[]`/`segments[]`；Qwen3-ASR、Whisper Tiny 当前返回空数组，不伪造时间戳。
SenseVoice 额外返回 `lang` / `emotion` / `event` 副语言标签；ASR 转写结果不含
说话人字段，归属判定请用声纹接口。TTS voice 请先调用
`/v1/audio/voices?model=<模型 key>` 并使用返回 ID。

超过 30 秒的音频会自动做 VAD 分段解码（`VVOICE_VAD_SPLIT_SECONDS` 可调，0 禁用），避免长音频识别劣化；`verbose_json` 附带 `segments_decoded`。

完整实时 schema：`http://<VOS-IP>:22700/docs` 或 `/openapi.json`；V-Router
接入契约见仓库 docs/v-router-discovery.md。
