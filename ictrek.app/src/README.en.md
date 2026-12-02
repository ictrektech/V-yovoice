# V-Voice

When upgrading, keep the app storage and select the updated installation Profile. Use `amd-cpu` for `amd`, `arm-cpu` for `arm`, and `jetson-orin` for `l4t`. For `thor`, choose `jetson-thor` or `dgx-spark` according to the hardware. Select `jetson-thor` if the device only advertises the legacy `thor-spark` identifier. API upgrades must supply the updated ID in `profiles`. When rolling back, select the corresponding old Profile. Inference API requests stay the same.

Open **Manage node deployments** under **Model Management → Speech and speaker models**. Deploy to a node, choose a model and **Automatic**, **Read-only Model Hub mount** or **Transfer to node**, then prepare and register. Choose the primary node or a remote deployment in the **Execution node** field of the speech recognition, synthesis or speaker form. See **API Documentation** for model coverage and request fields. Read-only mounts use NFS or the target Model Hub according to the Scheduler node setting. Compatible compute backends generate and verify the manifest from the read-only mount. Install the model on the primary before choosing transfer. Use **Workbench execution node** for generation, character previews, cue regeneration, melody tools, lyric alignment and score rendering. Register all models required by the task on the chosen deployment first.

In V-Voice, open **Model Management → Speech and speaker models → Remote nodes**. Choose a target and deploy its Profile image. When the backend is running, choose **Prepare and register SenseVoice**. The main instance must already have SenseVoice weights. Then open **Speech Recognition → Remote nodes**, explicitly choose a model and node, and upload audio. The result names the actual node.

The workbench uses ONNX and audio.cpp GGUF backends, without a PyTorch runtime.
The four PyTorch-only music models and their separate Background music page/API
are removed; GGUF music generation, speech, voice cloning and scores remain.
Existing model files, projects and audio are preserved.
Use **Prepare models** on each feature page to download, pause or resume the
relevant models through V-Scheduler / ModelScope without leaving your work.

The additional `seaco-paraformer-zh` model is installed through V-Scheduler from
`vivibit/v-voice-seaco-paraformer-zh-int8`. It uses CPU ONNX Runtime on every profile,
with two INT8 ONNX graphs and no PyTorch/FunASR inference dependency. It supports
Chinese batch transcription and request-scoped neural hotwords (inline, UTF-8 file,
or saved sets); each phrase is limited to 10 characters after removing spaces.
No bias score is needed. Translation, streaming and word timestamps are not exposed.
The existing `paraformer-zh` remains available.

V-Voice is a public ASR / streaming ASR / TTS / speaker-recognition service powered
by ONNX runtimes. Models are installed through V-Scheduler's built-in model repository
and shared globally. Its gateway discovers public capabilities through the discovery endpoint.
No separate Model Hub or V-Router installation is required.

## Realtime dialogue

The AMD CUDA, Jetson / L4T and Thor profiles provide full-duplex Chinese and English
conversations with Haru. Choose one of the three preset characters: casual chat, language
practice or an interview. V-Scheduler downloads the model on demand, and only one
conversation can run on a device at a time. Calls default to 180 seconds; after hang-up
the model stays warm for the configured idle period, then unloads and releases its permit.

Microphone permission is requested on the first session. Use headphones so the model
does not hear its own speaker output and start talking to itself. The speech.cpp worker
is built for each profile's CUDA architecture; CPU-only and unadapted profiles hide the entry.

Host OpenAI-compatible endpoint: `http://<VOS-IP>:22700/v1`.

Models are hot-loaded on their first inference request, with up to two resident
runtime instances by default. Global and per-model-key inference concurrency both
default to two; excess requests wait. The console About button shows the app
version (injected from the package `APP_VERSION` env var), profile, and provider;
the hotwords page manages saved hotword sets with model-format export; the speaker
page enrolls voiceprints and runs 1:N identification / 1:1 verification; TTS audio
can be downloaded directly.

## Streaming recognition

`zipformer-zh-streaming` and `zipformer-en-streaming` accept streamed audio and
recognize in realtime:

```bash
# HTTP chunked: incremental decode, final transcript when the body ends
curl 'http://<VOS-IP>:22700/v1/audio/streaming/transcriptions?model=zipformer-zh-streaming&format=pcm' \
  --header 'Transfer-Encoding: chunked' --data-binary @audio.pcm

# WebSocket: binary PCM frames return partials; send {"type":"finish"} for the final
# ws://<VOS-IP>:22700/v1/audio/streaming/ws?model=zipformer-en-streaming
```

## Speaker recognition

`speaker-campplus-zh-en` (zh+en) provides voiceprints: enroll via the management
endpoint `POST /api/v1/speakers` (name + audio, >=10s recommended), then identify
1:N with `POST /v1/audio/speakers/identify`, verify 1:1 with `POST
/v1/audio/speakers/verify`, and list the library via `GET /v1/audio/speakers`.
Cosine-similarity threshold defaults to 0.6. Enrollment persists once
(app storage `data/speakers.json`) and stays comparable indefinitely.

Combined mode (ASR + speaker attribution in one call): transcription and
streaming endpoints accept the optional `speaker_model` (plus
`speaker_threshold`); the same audio is attributed while being transcribed and
`verbose_json` / the streaming final message carry a `speaker` block. Omitting
the parameter keeps requests fully OpenAI-compatible:

```bash
curl 'http://<VOS-IP>:22700/v1/audio/transcriptions' \
  -F file=@sample.wav -F model=sensevoice-int8 \
  -F speaker_model=speaker-campplus-zh-en -F response_format=verbose_json
```

## Hotword ASR API

Qwen3-ASR (0.6B / 1.7B), `zipformer-en`, and both streaming Zipformers accept
hotwords: one-shot `hotwords` text, an uploaded UTF-8 `hotwords_file`, and the
repeatable saved-set reference `hotwords_set` are merged and deduplicated (max 64
phrases / 4096 UTF-8 bytes). Zipformer models also accept `hotwords_score` from 0
to 10 (default 1.5). Saved sets are managed through `/api/v1/hotwords`; uploaded
tables are converted in the background into `text` / `qwen3` / `zipformer` formats.

```bash
curl 'http://<VOS-IP>:22700/v1/audio/transcriptions' \
  -F file=@sample.wav -F model=qwen3-asr-0.6b \
  -F 'hotwords=Huawei,Ascend,V-Voice' -F hotwords_set=hw_1a2b3c4d \
  -F language=en -F response_format=verbose_json
```

SenseVoice, Paraformer, and Zipformer return OpenAI-style `words[]` and
`segments[]` in `verbose_json`; Qwen3-ASR and Whisper Tiny return empty arrays
without fabricating timestamps. SenseVoice adds `lang` / `emotion` / `event`
paralinguistic labels; ASR output never contains a speaker field — use the speaker
endpoints for attribution. Query `/v1/audio/voices?model=<model key>` before TTS
and use a returned voice ID.

Audio longer than 30 seconds is automatically split with VAD before decoding (`VVOICE_VAD_SPLIT_SECONDS`, 0 disables), preventing long-audio degradation; `verbose_json` includes `segments_decoded`.

See `http://<VOS-IP>:22700/docs` or `/openapi.json` for the live complete schema
and docs/v-router-discovery.md in the repository for the V-Router contract.
