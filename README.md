## V-Voice for VOS

开发评测见[中文语音转写离线快测](docs/asr-quick.md)。在 Linux NVIDIA 构建机上用同一批 100 条样本比较模型，生成可回听的 HTML 报告与 JSON 明细。

在 VOS「语音转写」中将校对稿和录音导入 HybRAG，支持历史记录多选、失败重试、重复检测和确认更新。点击问答引用的时间范围即可回听。 [使用说明与 API](web/public/voice-import.html)

In VOS, select a reviewed transcript or several history entries in Speech transcription to import recordings and captions into HybRAG. Retry failed items, confirm edits and play cited excerpts in answers. [Workflow and API](web/public/voice-import.en.html)

Open **Manage node deployments** under **Model Management → Speech and speaker models**. Choose a **Target node** and click **Deploy backend**. **Advanced options** shows the target image and optional CPU and memory limits. NFS models register automatically once the target can read the revision verified on the primary. With a separate Model Hub, select a model and click **Download on this node and register**. For copy mode, use **Local models** to check or install the model on the primary, then click **Prepare and register model** for the target. A policy change withdraws old placements from new requests while accepted jobs finish. Use **Execution node** in the speech recognition or synthesis form. Remote recognition is converted to 16 kHz mono on the primary and split by the target model's duration and byte limits before each part is submitted; oversized input returns a readable error instead of being sent as one large file. On the speaker identification page, the selector above the forms applies to enrollment, identification and verification. Use **Workbench execution node** for project generation and sound effects, subtitle cue regeneration, character previews, lyric alignment, melody planning and extraction, and score previews. Prepare every model used by the job on the selected deployment. The result shows the actual node.

在「模型与节点 → 节点部署管理」选择节点、部署后端。节点卡片显示运行状态、硬件 Profile 与权重策略：NFS 节点会登记主节点已核验且目标可读取的同一版本；目标节点自管 Model Hub 时，用「在此节点下载并登记」；复制模式先在下方按需显示的「本机模型」清单准备主节点权重。权重设置切换期间等待已接收任务结束，再按新来源恢复登记。

The VOS build supports selecting a registered SenseVoice deployment for one-shot transcription. Administrators deploy the same V-Voice image with V-Scheduler and prepare the model on the target node. Use **API documentation → Cross-node transcription** for placement discovery, deployment and inference calls.

If the target selector is disabled, check **Manage node deployments** for the reason. Add missing nodes in V-Scheduler, fix the node's SSH settings, or choose a Profile with an image published in the installed V-Voice package. Wait for the target model to register before using the node for inference. The administrator's `GET /api/v1/compute/deployments` response includes the node diagnostics in `nodes`.

The embedded speech and API pages display the workbench theme from first paint. This changes the page presentation; the model, execution and API contracts remain the same.

The yovoice v0.10.0 source update adds a player-bar **Align lyrics** shortcut for versions with unaligned lyrics. Prepare the approved lyric alignment model on the selected workbench execution node, then use the shortcut on that version. In the YuE2 melody score, use the score menu to shift the vocal by an octave, select a key, or match chords in repeated sections. These edits apply to the current score and can be undone in the score editor. The shortcut uses the existing scheduled lyric alignment operation. These controls add no public API endpoints.

On desktop, update to audio.cpp v0.9.7 to generate speech with CosyVoice 3. Settings → Models → LoRA manages YuE2 styles, and Community Music opens from the sidebar. VOS keeps the approved audio.cpp v0.9.3 image and the V-Scheduler model workflow. CosyVoice 3 requires a newer engine on the selected VOS node before it can run there.

V-Voice 0.0.42 packages V-Scheduler 0.0.142 as its minimum dependency. Use the Thor/Spark image for DGX Spark placements. SenseVoice uses CUDA on that profile.

In V-Voice, open **Models & Nodes → Manage node deployments** to deploy to a compatible node and register models. Each node card shows its status, hardware Profile, and weight policy (`Target Model Hub`, `NFS shared weights`, or `Transfer to node`); copy mode requires weights on the primary (managed in the conditional **Local models** list below). To transcribe, select the execution node in **Transcribe**, then upload audio. Verify the execution node shown in the result. V-Voice calls V-Scheduler with its own service identity to deploy, transfer weights and register the model.

在 V-Voice 内打开「模型管理 → 语音与声纹模型 → 远端节点」部署后端、准备并登记 SenseVoice。从「语音识别 ASR → 远端节点」选模型和节点后上传文件，结果显示实际节点。

Open V-Voice from the VOS app drawer to use platform models and inference.
The experimental `make dev-browser` local service workflow has been removed.

Model discovery reuses Model Hub's per-file verification records. For models with
an expected SHA-256 and no usable record, V-Voice verifies the weights once and
saves the result in persistent app storage. Changed files are verified again.
Model discovery and management APIs retain their existing status fields.

Streaming transcription over HTTP and WebSocket defaults to 200 MiB of input and
1,800 seconds of decoded audio per request or session. Set `VVOICE_MAX_UPLOAD_MB`
and `VVOICE_STREAMING_MAX_SECONDS` in VOS app settings. Exceeding a limit returns
HTTP 413 or WebSocket close code 4413. See the streaming section in the app's API guide.

On Jetson Orin, scheduled streaming recognition exits its recognizer process
at the end of each session to release native runtime memory. Each session loads
the model again. Existing HTTP and WebSocket clients can use the same API.

VOS uses sherpa-onnx / ONNX Runtime for speech and audio.cpp for GGUF speech,
voice cloning and music, plus native soundfont score rendering. Runtime images do
not install PyTorch, Transformers or Diffusers. CUDA libraries are copied into a
clean runtime stage rather than inheriting the full GPU development image.
AMD64 CUDA builds preserve cuDNN symbolic links and mount Sherpa installation
wheels read-only during installation, avoiding duplicate libraries and archived
installers in the shipped layers without changing runtime versions or features.

The PyTorch-only ACE-Step 1.5 Turbo (original weights), Stable Audio 3 Small-Music,
Stable Audio 3 Medium and MusicGen Small have been removed, along with their
separate Background music page and `/v1/audio/music/generations` /
`/api/v1/music-models` endpoints. The audio.cpp GGUF versions of ACE-Step
and YuE2 remain in **Music generation**; score arranging and every existing speech
API remain available. No installed weights, shared directories, projects or audio
are deleted. Rollback can reuse those files with the preceding release.

The upstream v0.5.0 integration uses audio.cpp v0.9.3 and retains 60 creation
variants, including six new TTS families and Stable Audio 3 GGUF music/sound effects.
Installed previous weights remain usable against a fixed, verified file manifest;
administrators can update them through the shared model repository. Story tracks
can import generated audio, and Stable Audio can remix a confirmed version.
VOS only accepts the current user's Scheduler-confirmed source audio. New weights
and the new runtime still need target-device approval; desktop CUDA performance
settings are not exposed as uncalibrated VOS user preferences. Database v3 upgrades
keep an automatic v2 backup; rollback must restore that database snapshot.
Runtime changes require a complete image rebuild, including audio.cpp v0.9.3;
application/assets overlays alone do not upgrade the bundled engine.

The post-v0.5.0 upstream sync adds optional Qwen3 ASR reference transcription,
audio transcription and speech subtitle export on desktop, plus download retries,
backup recovery and clearer operation errors. VOS keeps its existing scheduled
speech service; these new desktop tool actions remain unavailable in VOS until
they are integrated with Scheduler approval and result confirmation. The shared
catalog retains the optional ASR package without exposing it as a TTS model.

Desktop model downloads now resume in separate package directories; cancellation preserves installed and imported files. Changing the model directory verifies recoverable packages in the background. Desktop synthesis also supports engine-advertised runtime controls and live playback; VOS continues to enforce Scheduler-approved settings. Database v4 records pending downloads and backs up a v3 database before upgrading; restore that backup when rolling back to v3-only code. See [model management](docs/models.md#model-downloads-and-recovery).

Each feature page has a **Prepare models** button. It opens only the relevant
speech, creator or soundfont models in a dialog on the current page, with download,
pause, resume and verification states using V-Scheduler / ModelScope. Closing it
returns to the same page and leaves downloads running. Model administrators are
still required for shared downloads. The full model manager remains available.
The optional `export-seaco` development extra uses Torch only for offline model
export and is never installed in service images; SeACo inference remains ONNX-only.

`VVOICE_CPU_MODELS` applies consistently to ASR, TTS and speaker models. Explicit
unload and LRU eviction collect unreachable objects and attempt to return free
CPU heap pages; this is best effort, not proof that GPU/native execution stopped.
The isolated `scripts/calibrate-cpu-voice-worker.py` requires an outer Scheduler
permit and records three rounds of unchanged 512-character TTS / 20-second ASR,
RSS and host available memory; never run it by disabling production admission.

Model management expands in the VOS sidebar into speech models and creator models/soundfonts;
there is no second, easily missed category tab bar. VOS settings scroll independently.
The settings model-management action stays inside the workbench; the standalone
compatibility console also provides an explicit return-to-workbench link.
Embedded service forms inherit the workbench theme. API documentation includes the private
music/score RPC contract, job polling/cancellation and authenticated result download;
these are explicitly distinguished from the public OpenAI-compatible speech endpoints.
Import-only variants do not offer a remote download in either manager; stopping a
download only cancels active tasks whose file selection overlaps the chosen model.
The v0.3.0 integration adds 12 workbench languages, grouped precision choices,
YuE2 melody planning and SheetSage2 song transcription. Melody planning,
transcription and soundfont previews require approved V-Scheduler model mappings;
results remain private until Scheduler confirms success. The desktop Ocho assistant,
including its file and command tools, is unavailable in VOS. See the
[integration record](docs/upstream-integration.md) for validation limits.
The VOS sidebar exposes Realtime dialogue alongside Speech and Transcribe when supported,
and groups Model management and API documentation in the VOS section below.
The legacy ASR, original TTS, Speaker recognition and Hotword pages are no longer sidebar tabs,
but their existing API paths and standalone service console remain available.
The creative editor stays mounted when opening these pages. VOS userinfo uses integer `enable: 1`;
disabled or malformed identities are rejected rather than treated as signed in.
LAN HTTP uses secure random UUIDs and S256 PKCE without requiring WebCrypto.
Automatic scheduling uses a VOS-authenticated, versioned server-to-server binding;
credentials stay in this app's private storage and reload without restarting.
New node approvals declare input-limit protocol v1 and enforce their measured text,
speed, encoded-audio size, source sample rate and duration before native model loading.
Audio decoding is bounded; oversized direct and gateway requests do not acquire a compute permit.
Remote SenseVoice weights are registered after verification, with optional matching calibration.
Use `GET /api/v1/voice/compute/placements` and `POST /api/v1/voice/compute/transcriptions`
on V-Scheduler to select a registered placement. The synchronous call queues on the selected
node until the worker and its resources are available. The 180-second V-Voice wait includes
queueing and execution. Before submitting, V-Voice converts the upload to 16 kHz mono and
splits it within the target model's approved duration and byte limits; rejection from the
worker returns an actionable message rather than `BACKEND_TRANSFER_CONFLICT`. A successful
response identifies the actual node and executor.

远端 SenseVoice 权重校验通过后即可注册，可选用匹配的实测校准。调用 V-Scheduler
的上述接口指定已登记位置。资源或后端忙时任务在所选节点排队，V-Voice 的同步等待
包含排队和执行，最长 180 秒。成功响应返回实际执行节点与执行器。
The ASR page reads `/api/v1/models/{key}/input-limits` before submitting calibrated
models. It uses the upstream browser audio helpers to resample to 16 kHz, mix down
to mono PCM WAV, and send consecutive parts within both duration and byte limits.
Each part uses the existing public endpoint and its own scheduling permit; progress
and cancellation are available. Original files must fit `VVOICE_MAX_UPLOAD_MB`
(default 200 MiB), and their format must be supported by the browser. Legacy
approvals keep the original upload path. Service callers can instead send one
original file to `POST /v1/audio/transcriptions/full`: V-Voice probes and decodes
it with the image's `ffmpeg`, mixes to mono 16 kHz, applies VAD and model-derived
byte/duration splitting, then validates and admits every part separately before
merging the ordered text. The endpoint is limited to calibrated ASR models,
defaults to 30 minutes, uses `VVOICE_MAX_UPLOAD_MB` for encoded size, and returns
`complete: true` only after every part succeeds. Errors carry a stable `error.code`
and any completed text under an explicitly `complete: false` partial block.
`/api/v1/models/{key}/input-limits` publishes the exact full-file limits and a
processing version. The strict single-part endpoint remains unchanged. The
request-body cap now follows approved encoded-audio sizes, bounded by the
configured upload cap. See
[the complete-file contract and v-harness integration notes](docs/full-file-transcription.md).
The installable v-harness plugin is maintained in
[`integrations/v-harness/tool-v-yovoice`](integrations/v-harness/tool-v-yovoice)
and is released as a prebuilt `.tgz` rather than bundled into the VOS service image.
The [versioned plugin download](https://github.com/ictrektech/V-yovoice/releases/download/harness-plugin-v0.4.0/ictrek-dsh-tool-v-yovoice-0.4.0.tgz)
points at the current plugin release; check host compatibility before upgrading.
The plugin can also dictate speech into the unsent chat draft, with recognition kept separate from message submission.
Qwen3-ASR 0.6B and 1.7B accept their own approved duration, source sample-rate,
encoded-byte and hotword limits; they do not inherit SenseVoice approval.
`cohere-transcribe-2.0` (2B Q8_0 GGUF via `audio.cpp`, 14 languages, verbatim by
default, no hotwords) likewise requires its own device-measured calibration and
V-Scheduler approval, while keeping the transcription API contract unchanged. The ASR
selector distinguishes downloaded files from inference approval on this device
and disables models missing approval or a valid input calibration. Resource
availability is still checked for every request. Calibration values must come
from measurements on the matching device and runtime, including confirmed stop.
Image preparation also builds the service console into `artifacts/frontend`;
application and asset overlays copy it along with `artifacts/web`, so console
fixes reach installed apps without retaining an older frontend from the base image.
See [the Scheduler-side handoff and actual-node acceptance gates](docs/scheduler-auto-binding.md).

This fork is the successor to `com.ictrek.v-voice`. It preserves the existing
V-Voice model catalog and APIs and adds the yovoice creation workbench/audio.cpp
models. Model support is additive, not a replacement by a curated subset.
All upstream downloadable model variants remain in the creation catalog;
upstream import-only entries retain their source requirements. Models are shared
through V-Scheduler's built-in model repository from ModelScope, not downloaded separately per user.
The VOS workbench and its dedicated API documentation page support English,
Simplified Chinese and Traditional Chinese, following VOS or an app-local override.

See [integration, public APIs, scheduling and rollback](docs/vos-integration.md)
and [retained speech-service documentation](docs/v-voice-legacy.md).
The VOS package requires the unified V-Scheduler app, which includes the gateway
and model repository; separate V-Router and Model Hub installations are unnecessary.
The sections below describe the original upstream desktop app; they do not imply
that VOS images or releases have passed their release gates. Fork source and
merge baseline are recorded in [UPSTREM](UPSTREM).

VOS releases require verified images for all six Profiles. Rebuild affected
images and record any reviewed reuse of unaffected images in the release runbook's
format. The version script checks the Feishu references before creating the
trigger tag, and packaging checks them again in the finished archive.
VOS packaging also verifies current published dependency versions. Private GitHub
repositories are checked through the existing approved App Store SSH tunnel,
including the published archive, without copying a broad GitHub token into CI.
The manual Actions trigger checks dependency access only; it does not package,
publish or install an application. See [the VOS release guide](ictrek.app/README.md).

<p align="center">
  <img src="web/public/v-voice.png" width="96" alt="V-Voice" />
</p>

<h1 align="center">V-Voice</h1>
<p align="center">Give your words a voice. Compose your ideas into songs.</p>
<p align="center">
  <a href="https://yovoice.leemysw.com"><img src="https://img.shields.io/badge/website-yovoice.leemysw.com-10b981?style=flat-square" alt="Website" /></a>
  <a href="https://github.com/leemysw/yovoice/releases/latest"><img src="https://img.shields.io/github/v/release/leemysw/yovoice?style=flat-square&label=release&color=blue" alt="Latest release" /></a>
  <a href="https://github.com/leemysw/yovoice/releases"><img src="https://img.shields.io/github/downloads/leemysw/yovoice/total?style=flat-square&color=8b5cf6" alt="Downloads" /></a>
  <a href="https://github.com/leemysw/yovoice/actions/workflows/check.yml"><img src="https://img.shields.io/github/actions/workflow/status/leemysw/yovoice/check.yml?branch=main&style=flat-square" alt="Build status" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-orange?style=flat-square" alt="License: Apache-2.0" /></a>
  <a href="https://glama.ai/mcp/servers/leemysw/yovoice"><img src="https://glama.ai/mcp/servers/leemysw/yovoice/badges/score.svg" alt="Glama MCP server score" /></a>
  <a href="https://mcpservers.org/servers/leemysw/yovoice"><img src="https://mcpservers.org/badge.svg" alt="Listed on mcpservers.org" /></a>
  <img src="https://img.shields.io/badge/macOS-14%2B-black?style=flat-square" alt="macOS 14+ (Apple Silicon)" />
  <img src="https://img.shields.io/badge/Windows-10%2F11-0078D4?style=flat-square" alt="Windows 10/11 (x64)" />
  <img src="https://img.shields.io/badge/Linux-x64-FCC624?style=flat-square" alt="Linux (x64)" />
</p>
<p align="center">
  <a href="https://www.producthunt.com/products/yovoice?embed=true&amp;utm_source=badge-featured&amp;utm_medium=badge&amp;utm_campaign=badge-yovoice" target="_blank" rel="noopener noreferrer">
    <img alt="yovoice - Local-first voice, music, and score creation studio | Product Hunt" width="250" height="54" src="https://api.producthunt.com/widgets/embed-image/v1/featured.svg?post_id=1293995&amp;theme=light&amp;t=1793070018670" />
  </a>
</p>
<p align="center">
  <a href="https://macpip.com/apps/yovoice?ref=badge">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://macpip.com/badge/yovoice.svg?theme=dark" />
      <img src="https://macpip.com/badge/yovoice.svg" height="58" alt="Listed on MacPip" />
    </picture>
  </a>
</p>
<p align="center">
  <a href="https://www.star-history.com/leemysw/yovoice">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/badge?repo=leemysw/yovoice&type=rank&theme=dark" />
      <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/badge?repo=leemysw/yovoice&type=rank" />
      <img alt="Star History Rank" src="https://api.star-history.com/badge?repo=leemysw/yovoice&type=rank" width="250" height="55" />
    </picture>
  </a>
  <a href="https://trendshift.io/repositories/239687?utm_source=trendshift-badge&amp;utm_medium=badge&amp;utm_campaign=badge-trendshift-239687">
    <img src="https://trendshift.io/api/badge/trendshift/repositories/239687/daily?language=TypeScript" alt="leemysw%2Fyovoice | Trendshift" width="250" height="55"/>
  </a>
</p>
<p align="center">English · <a href="README_zh.md">简体中文</a></p>

<p align="center"><a href="https://yovoice.leemysw.com">Website</a> · <a href="docs/cli.md">CLI & Agent Skill</a> · <a href="docs/api.md">API / MCP Deployment</a> · <a href="docs/development.md">Development</a></p>

---

yovoice is an open-source, local-first audio and music creation studio for macOS, Windows and Linux.

Turn text into expressive speech, natural cloned voices, complete vocal songs, and multi-track scores right on your machine. Featuring zero-shot voice cloning, emotional performance controls, AI music generation with lyrics, and General MIDI score arranging—**all running 100% locally with zero cloud API calls, zero per-character fees, and zero Python environment headaches.**

![yovoice creation workspace — browser preview](docs/images/yovoice-workspace.png)

---

## Why yovoice?

- 🔒 **100% Local Privacy**: Runs entirely on your local GPU/CPU. Your manuscripts, reference voices, and creations never leave your computer.
- 💸 **Zero Recurring Fees**: Say goodbye to per-character/per-minute meters and expensive cloud voice/music subscriptions.
- ⚡ **Native C++ Performance (No Python Hell)**: Powered by [audio.cpp](https://github.com/0xShug0/audio.cpp) v0.9.7. Ships with bundled Windows CUDA 12.4/13.3 runtimes and native macOS Metal support. Double-click and create—no Conda or PyTorch conflicts.
- 🎛️ **Creator Workstation**: Multi-take versioning for side-by-side comparison, waveform trimming, timeline scrolling, and clean stems/MIDI export.
- 🤖 **MCP & AI Agent Ecosystem**: Chat with DeepSeek, Qwen, Claude, OpenAI, or local Ollama to create and edit works end to end. Includes a native Model Context Protocol (MCP) server for Cursor and Claude Code.

---

## Features

- **Speech, voice design and cloning** — clone a reference voice, design a voice from a description, adjust emotion and delivery, and edit takes on a timeline.
- **Story dubbing** — import text or subtitle files, assign a character to each line, and generate line by line.
- **Transcribe and subtitles** — turn audio or video into timed subtitle lines and export SRT / WebVTT, fill in a reference transcript automatically, or export aligned subtitles for a speech version.
- **Music** — write a style and lyrics with section markers, then generate songs or instrumentals with ACE-Step 1.5, or songs and score-based instrumentals with YuE2, or instrumental music and sound effects from an English description with Stable Audio 3; the playback page syncs lyrics to the vocals. Separate any song into six stems and mix them in the stem studio, or transcribe it to multi-instrument MIDI.
- **Score** — write parts by bar and beat, import MIDI or let an Agent compose, render with a General MIDI sound font, and export MIDI and stems. See [Score](docs/score.md).
- **Optional AI service** — the built-in assistant panel chats with DeepSeek, Qwen, Kimi, OpenAI, Anthropic, Ollama or any compatible API and acts on your works: it writes arrangements and lyrics, edits text, assigns voices and starts generation; keys stay on this computer. See [AI service](docs/ai.md).
- **12 interface languages** — English, 简体中文, 繁體中文, 日本語, 한국어, Español, Français, Deutsch, Português (Brasil), Русский, Italiano and Tiếng Việt; switch anytime in Settings, no restart needed.

---

## Supported Models

| Use | Models |
| --- | --- |
| Voice cloning and emotion | IndexTTS 2.0 / 2.5, Qwen3-TTS Base |
| Voice design and cloning | VoxCPM2, OmniVoice, Qwen3-TTS VoiceDesign, Breeze TTS 2, Ming 3.0 TTS |
| More voice cloning | XTTS v2 (17 languages), Plapre 3 (Danish), Fish Audio Drama 3 (speaker and event tags), Audio8 TTS Realistic (11 languages), Fish Audio S2 Pro (directions in square brackets), CosyVoice 3 (delivery instructions and Chinese dialects) |
| Built-in voices | Kokoro-82M, Qwen3-TTS CustomVoice, Voxtral 4B TTS, Gradium Phonon |
| Songs and instrumentals | ACE-Step 1.5 Turbo / XL Turbo, YuE2 3B, MiniMax-Music3 (sung songs) |
| Instrumentals and sound effects | Stable Audio 3 Small Music / Small SFX / Medium, MOSS-SoundEffect v2 |
| Speech recognition and subtitles | Qwen3 ASR 0.6B / 1.7B, Confucius4-R2T2, Parakeet TDT 0.6B v3, MOSS-Transcribe-Diarize (with speaker labels) |
| Stems, MIDI and lyric alignment | HTDemucs 6-stem, BS-RoFormer, MuScriptor, Lyric Aligner, SheetSage2 |

All models are downloaded inside the App or with the CLI. See [model selection](docs/models.md) for file sizes, hardware requirements, inputs and examples. OmniVoice, YuE2, Breeze TTS 2, Voxtral 4B TTS, Fish Audio S2 Pro and MuScriptor weights are restricted to non-commercial use; XTTS v2 and Drama 3 use their own Coqui and Fish Audio licenses; Stable Audio 3 is free below USD 1M annual revenue under the Stability AI Community License; MiniMax-Music3 uses its own community license, which asks that published music be labelled as AI-generated.

---

## Installation

Choose the package for your platform from the repository’s [Releases](../../releases) tab or visit the [official website](https://yovoice.leemysw.com).

| Platform | Package | Install |
| --- | --- | --- |
| macOS 14+ · Apple Silicon | `.dmg` | Open the disk image and drag yovoice to Applications |
| Windows 10/11 · x64 | `-setup.exe` | Run the installer, then open yovoice from the Start menu |
| Windows 10/11 · x64 · NVIDIA GPU | `-cuda12.4-setup.exe` | Bundles the CUDA 12.4 runtime; works with older GPUs and drivers and uses the GPU from first launch |
| Windows 10/11 · x64 · NVIDIA GPU | `-cuda13.3-setup.exe` | Bundles the CUDA 13.3 runtime; needs a newer driver, smaller download |
| Linux · x64 (Debian/Ubuntu) | `-linux-x64.deb` | `sudo apt install ./yovoice-<version>-linux-x64.deb`, then open yovoice from the application menu |
| Linux · x64 (other distributions) | `-linux-x64.tar.gz` | Extract and run `./install.sh` to add yovoice to the application menu for the current user |

The Windows installer downloads and installs [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) if needed. Models are downloaded inside the app; uninstalling preserves user data in `~/.yovoice`.

On Linux the app needs WebKitGTK 4.1 (`libwebkit2gtk-4.1-0` on Debian/Ubuntu, `webkit2gtk4.1` on Fedora, `webkit2gtk-4.1` on Arch); the `.deb` installs it automatically. Linux runs on the CPU out of the box, and a Vulkan GPU runtime can be downloaded in Settings → Inference engine. The Linux app doesn't update itself yet; download new versions from Releases.

Check for updates from the app menu on macOS or Windows. Updates are also checked and downloaded in the background; restart to install when ready. Windows updates download only the app (`-update.exe`) and keep the installed runtime; when a release recommends a newer runtime you can upgrade it in Settings → Inference engine.

---

## Quick Start

1. **Set up a model.** Download a model in Settings (e.g. Kokoro-82M for fast narration, or VoxCPM2 for cloning).
2. **Create a project.** Choose Story dubbing, Speech generation, Music, or Score.
3. **Add content.** Enter text, lyrics, or notes, then pick a character and adjust style.
4. **Generate audio.** Select Generate, then preview, compare takes, edit, and export.

---

## CLI & Agent Skill

Give your agent the [yovoice Skill](https://github.com/leemysw/yovoice/tree/main/skills/yovoice) link and ask it to install the Skill and set up the local CLI, engine, and model:

> Install this Skill and set up yovoice for local speech generation: https://github.com/leemysw/yovoice/tree/main/skills/yovoice

Then describe what you want:

> Read narration.txt using voice.wav as the reference voice, with a calm delivery, and save it as narration.wav.
>
> Write an acoustic pop song about the last train home with YuE2 and save it as song.wav.

The agent runs the standalone CLI for speech, songs, sound effects, transcription and stem separation without opening the desktop app. See the [CLI guide](docs/cli.md) for details.

---

Run `yovoice serve` to provide an authenticated HTTP API and MCP inference service for other machines. See the [API / MCP deployment guide](docs/api.md) for deployment and client examples.

<a href="https://glama.ai/mcp/servers/leemysw/yovoice"><img width="380" height="200" src="https://glama.ai/mcp/servers/leemysw/yovoice/badges/card.svg" alt="yovoice MCP server on Glama" /></a>

## Development

```sh
make install
make app-run
```

See the [development guide](docs/development.md) for prerequisites. It also covers browser preview, tests, and project structure. For how the processes and packages fit together, see [Architecture](docs/architecture.md).

---

## Community

Scan the QR code with WeChat to join the yovoice user group. If the code has expired, open an [issue](../../issues) and we will post a new one.

<p align="center"><img src="docs/images/Group%20chat_%E3%80%90YOVOICE%E3%80%91%E4%BA%A4%E6%B5%81%E7%BE%A4.png" width="240" alt="yovoice WeChat group QR code" /></p>

---

## Contributing

Bug reports, feature suggestions, and pull requests are welcome. Include your platform, model, and steps to reproduce when reporting a problem. Run `make check` before submitting code changes.

---

## Acknowledgements

- [audio.cpp](https://github.com/0xShug0/audio.cpp) by ShugoAI — the local audio inference engine.
- [VoxCPM](https://github.com/OpenBMB/VoxCPM) — voice design and cloning models, licensed under Apache-2.0.
- [IndexTTS](https://github.com/index-tts/index-tts) — the speech synthesis models behind yovoice.
- [OmniVoice](https://github.com/k2-fsa/OmniVoice) — voice design and cloning models.
- [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) — voice cloning, built-in voices, and text-guided voice design.
- [ACE-Step](https://github.com/ace-step/ACE-Step-1.5) — music generation from style prompts and lyrics.
- [YuE](https://github.com/multimodal-art-projection/YuE) — full vocal song generation from lyrics.
- [Stable Audio 3](https://huggingface.co/stabilityai/stable-audio-3-medium) by Stability AI — instrumental music and sound effects from text. Powered by Stability AI.
- [MiniMax-Music3](https://huggingface.co/MiniMaxAI/MiniMax-Music3) by MiniMax — sung songs from style prompts and lyrics.
- [MOSS-SoundEffect](https://huggingface.co/OpenMOSS-Team/MOSS-SoundEffect-v2.0) by OpenMOSS — sound effects from Chinese or English descriptions, licensed under Apache-2.0.
- [Breeze TTS 2](https://huggingface.co/BreezeBlue/Breeze-TTS-2) — Chinese and English voice design and cloning.
- [go-meltysynth](https://github.com/sinshu/go-meltysynth), [MuseScore General](https://musescore.org/en/handbook/3/soundfonts-and-sfz-files#gm_soundfonts), [GeneralUser GS](https://www.schristiancollins.com/generaluser) and SGM-V2.01 by David Shan — the SoundFont synthesizer and sound fonts behind score rendering.
- Kokoro — lightweight speech synthesis with built-in voices: [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) and [Kokoro-82M-v1.1-zh](https://huggingface.co/hexgrad/Kokoro-82M-v1.1-zh).

---

## Star History

<a href="https://www.star-history.com/?repos=leemysw%2Fyovoice&type=date&legend=bottom-right">
 <picture>
   <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/chart?repos=leemysw/yovoice&type=date&theme=dark&legend=bottom-right" />
   <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/chart?repos=leemysw/yovoice&type=date&legend=bottom-right" />
   <img alt="Star History Chart" src="https://api.star-history.com/chart?repos=leemysw/yovoice&type=date&legend=bottom-right" />
 </picture>
</a>

---

## License

[Apache-2.0](LICENSE). Dependencies retain their [original licenses](THIRD_PARTY_NOTICES.md); IndexTTS models are covered separately by their [model license](web/public/model-license.txt).
# V-Scheduler 接入

新旧审批共存时，服务发现声明 `mixed_input_limits_version: 1`；调度绑定必须同时携带同版本及明确的 `legacy_unbounded_models`。旧模型名单与 `model_limits` 不得重叠，两者必须恰好覆盖已批准的 `models`。四个原生配乐模型始终要求独立的有界输入校准，不能进入旧模型名单。无效绑定被拒绝并保留上一份审批；输入校验和许可获取期间绑定变化时要求重试，避免跨版本使用预算。旧创作模型的目录别名仅用于输入校验，不授予额外同步执行器或改变原有异步任务类型。

VOS 安装依赖统一应用 `com.ictrek.v-scheduler`，打包时从已发布的 GitHub Release 或应用商店解析依赖版本，查询失败则停止打包。模型管理默认地址为 `http://v-scheduler-model-hub:6005`；保留 `MODEL_HUB_API_URL` 配置键供现有安装升级使用，已有安装需将该参数切换到新地址。

V-Scheduler 已内置模型仓库，无需独立安装 Model Hub。共享模型目录继续使用兼容配置键 `MODEL_HUB_SHARED_MODELS_PATH`（默认 `/data/vos_workspace/model_hub`），保留现有模型、导出路径和下载记录；这些历史命名不代表仍依赖旧应用。统一模型网关为 `http://v-scheduler-gateway:8080/v1`；资源调度接口为 `http://v-scheduler:38120/api/v1`。接入及资源授权契约见 [V-Scheduler 接入指南](https://github.com/ictrektech/V-Scheduler/blob/main/docs/application-integration.md)。模型目录可见不代表本地推理已获调度授权。

## 应用生命周期与资源停止

VOS 安装后，应用通过 Scheduler 的可信绑定获得 `lifecycle_protocol_version=1`，自动登记已批准的执行器并定时上报应用心跳；节点遥测仍由 V-Scheduler 的内置组件采集，不需要用户安装 Agent。正式入口为 `http://v-scheduler:38120/api/v1`，兼容别名继续可用。模型目录、原有安装参数和模型下载方式不变。

在 V-Scheduler「节点管理 → 应用统一接入」可查看实际节点、批准预算和运行中的执行。同步计算使用「停止并卸载」，异步任务使用「取消」；停止请求本身不释放预算。应用确认原生调用/子进程退出并卸载权重后才提交原执行的停止证明。未知执行或确认失败继续保留预约，避免把仍在运行的计算当成空闲；确认回执保存在应用私有目录，可在重启后重试。阻塞式原生调用须等待其实际返回，不能承诺立即中断。

完整流程、身份和接口见 [V-Scheduler 统一接入指南](https://github.com/ictrektech/V-Scheduler/blob/main/docs/application-integration.md#unified-lifecycle)。

发布纯应用层改动时，可在对应架构构建机上使用 `VVOICE_STUDIO_BASE_IMAGE=<已核验的同 profile 发布镜像> bash docker/build_image.sh --sheet <sheet> --version <版本> --application-only`，复用已校准的原生环境，仅更新当前 `vvoice/`、预先编译的 Go 程序和网页资产。随后用相同版本执行 `--publish-only --version <版本>` 推送并记录飞书。改变原生依赖、内核或目录契约时仍须完整构建。

构建前从本机运行 `python3 scripts/sync_build_source.py --host <host> --apply --bootstrap` 同步源码并准备 Node 22+/Go 1.26+。脚本默认先 dry-run，只写 `~/dev/repos/V-yovoice`，保留 `.git`、凭据、缓存、数据、模型和构建产物。Haru 专项验证与排障可按需运行实机脚本。 [手动验证说明](.agents/runbooks/vos-v-voice-release.md#haru-实机对话手动验证)

构建机已有同架构编译工具链时，可用 `VVOICE_AUDIOCPP_BUILD_BASE_IMAGE=<编译镜像>` 复用 audio.cpp 的编译环境。该参数仅影响多阶段构建的编译阶段，不改变所选 profile 的运行基础镜像或 CPU/CUDA 后端；成品仍检查不得包含 PyTorch。


### Task priority and cooperative preemption

Inference requests optionally accept `X-VScheduler-Priority: background|interactive|high`,
`X-VScheduler-Preemptible: true|false`, `X-VScheduler-Allow-Preemption: true|false`, and
`X-VScheduler-Force-Admission: true|false`. The default is background priority with all
three flags off. Preemption requires consent from both requests. Resources remain
reserved until native exit and model unload are confirmed. Synchronous requests are
never automatically replayed. Force admission requires a current administrator Bearer
identity verified by V-Scheduler; hard budgets, stop barriers and at least 1 GiB RAM
headroom remain enforced. Operator credentials are never persisted in tasks.
See the [unified integration guide](https://github.com/ictrektech/V-Scheduler/blob/main/docs/application-integration.md).

VOS 界面默认跟随平台语言，兼容旧版平台语言存储和新版语言广播；显式选择的语言仍优先。尚无就绪语音模型时，页面提示先下载模型，模型就绪后自动重试 V-Scheduler 接入，不要求用户部署 Agent。

自动接入同时兼容新版 VOS 身份接口和旧版 VOS 的 `user/check` 应用身份核验；只接受 V-Scheduler 的精确已启用服务身份，普通用户及其他应用不能交接授权。用户无需手工配置服务令牌，既有共享目录和兼容地址继续保留。

组合语音调用由 V-Scheduler 校准主任务的总预算；次模型可以使用不同执行器，但全部模型映射均须通过同一应用的执行器审批。


### V-Scheduler 请求排队

原生执行端通过 POST /scheduler/api/v1/permits/wait 申请准入，JSON 为 {"request":原 permits 请求,"wait_seconds":30}；默认等待 30 秒，X-VScheduler-Queue-Wait-Seconds 可设为 0..300，0 表示立即尝试。等待只保存身份与顺序，不预约模型权重，不启动或重放推理；超时返回 429 QUEUE_TIMEOUT。V-Voice、Desensitize、V-Sub 在本地执行锁之前进入统一队列，同一已批准原生进程只保留一条执行通道；不同进程的实际副本分别预算。授权强制请求先行，其后按本次任务优先级、等待老化和到达顺序执行。其他应用申请资源不会无条件卸载空闲 Ollama，只有内存不足才请求卸载，确认停止后才释放预算。

Native executors acquire admission with POST /scheduler/api/v1/permits/wait and {"request":the existing permits request,"wait_seconds":30}. X-VScheduler-Queue-Wait-Seconds accepts 0..300; the default is 30 and 0 attempts immediate admission. Waiters retain identity and ordering only, reserve no model weights, and never start or replay inference. A deadline returns 429 QUEUE_TIMEOUT. V-Voice, Desensitize and V-Sub enter the central queue before their local execution locks. One approved native process uses one execution lane; actual copies in different processes are budgeted separately. Authorized forced requests run first, followed by request priority, aging and arrival order. Other applications no longer unconditionally unload idle Ollama models: unloading requires memory pressure and confirmed native stop before releasing the budget.

VOS retains Kokoro 1.0 multilingual and 1.1-zh as administrator-provided import-only models; existing IDs, history and speech APIs remain supported.

## Complete VOS API reference

The in-app API page links to `/api-guide` (Chinese/English workflows and native fields), `/docs` and the active `/openapi.json`. VOS speech/shared management, private user workbench and Scheduler application binding use distinct identity contracts. The independent desktop/CLI HTTP and MCP guide remains in [docs/api.md](docs/api.md). Documentation source changes ship with the next app release; no new app/image is published in this documentation task.

## VOS video dubbing

Import timed subtitles into **Story dubbing**, then choose **Translate dubbing lines**. Pick a target language and a chat model visible to your VOS account in V-Scheduler. Review the source and translations side by side, edit the lines and save a new dubbed project. The project keeps the source timecodes and speaker assignments. Choose voice models that support the target language in **Speaker settings**. Generation runs through V-Scheduler and places each line at its subtitle start time. Shorten a line marked as overlong and regenerate its clip from the timeline.

In **Timeline → Export → MP4 with multiple audio tracks**, supply the original MP4 and pick the default audio track. The export preserves the video and original audio when present, adds the rendered dub and timed subtitles, and can mix an optional isolated background WAV under the dub. The source video can be up to one hour and all inputs combined can be up to 200 MiB. See **API documentation → Video dubbing and model updates** for the VOS contracts.

When an installed shared model is updating, **Prepare models** shows the download or verification progress while the current weights are still available.

### VAI build notifications

GitHub Actions reports new VAI product builds to the VAI Feishu group using repository secrets `FEISHU_APP_ID`, `FEISHU_APP_SECRET` and `VAI_FEISHU_CHAT_ID`. Failures include job and step details when available, plus a link to the run. VOS store publication is reported separately by vos-publisher.

For image builds, sync `.github/vai_notify.py` with the source and install Python 3. The build host uses `~/.feishu.json` and resolves the unique VAI group unless `VAI_FEISHU_CHAT_ID` is set. Notification failures preserve the build exit code. Covered scripts: `docker/build_image.sh`.
