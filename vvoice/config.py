from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    app_id: str = os.getenv("VVOICE_APP_ID", "com.ictrek.v-voice")
    app_version: str = os.getenv("APP_VERSION", "dev")
    profile: str = os.getenv("VVOICE_PROFILE", "local")
    host: str = os.getenv("VVOICE_HOST", "0.0.0.0")
    port: int = int(os.getenv("VVOICE_PORT", "7070"))
    modelhub_root: Path = Path(os.getenv("MODEL_HUB_SHARED_MODELS_PATH", "/modelhub"))
    model_hub_api_url: str = os.getenv("MODEL_HUB_API_URL", "http://v-scheduler-model-hub:6005").rstrip("/")
    catalog_path: Path = Path(os.getenv("VVOICE_CATALOG_PATH", str(Path(__file__).resolve().parents[1] / "catalog" / "models.json")))
    data_dir: Path = Path(os.getenv("VVOICE_DATA_DIR", "/data"))
    vos_userinfo_url: str = os.getenv("VOS_USERINFO_URL", "")
    haru_worker_path: Path = Path(os.getenv("VVOICE_HARU_WORKER", "/opt/vvoice/speechcpp/speech"))
    haru_model_path: Path = Path(
        os.getenv(
            "VVOICE_HARU_MODEL_PATH",
            "/modelhub/export/hf/sakasegawa/Haru-4B-GGUF/current/Haru-4B-Q8_0.gguf",
        )
    )
    dialogue_idle_unload_seconds: int = max(
        0, min(600, int(os.getenv("VVOICE_HARU_IDLE_UNLOAD_SECONDS", "120")))
    )
    dialogue_default_seconds: int = max(
        1, min(300, int(os.getenv("VVOICE_HARU_DEFAULT_SECONDS", "180")))
    )
    dialogue_max_seconds: int = max(
        1, min(300, int(os.getenv("VVOICE_HARU_MAX_SECONDS", "300")))
    )
    dialogue_idle_session_seconds: int = max(
        5, min(120, int(os.getenv("VVOICE_HARU_SESSION_IDLE_SECONDS", "15")))
    )
    dialogue_max_input_bytes: int = max(
        1, min(32 << 20, int(os.getenv("VVOICE_HARU_MAX_INPUT_BYTES", str(16 << 20))))
    )
    provider: str = os.getenv("VVOICE_PROVIDER", "auto").lower()
    num_threads: int = max(1, int(os.getenv("VVOICE_NUM_THREADS", str(os.cpu_count() or 2))))
    max_loaded_models: int = max(1, int(os.getenv("VVOICE_MAX_LOADED_MODELS", "2")))
    max_concurrent_inference: int = max(1, int(os.getenv("VVOICE_MAX_CONCURRENT_INFERENCE", "2")))
    max_concurrent_per_model: int = max(1, int(os.getenv("VVOICE_MAX_CONCURRENT_PER_MODEL", "2")))
    max_upload_mb: int = max(1, int(os.getenv("VVOICE_MAX_UPLOAD_MB", "200")))
    streaming_max_seconds: int = max(1, int(os.getenv("VVOICE_STREAMING_MAX_SECONDS", "1800")))
    full_transcription_max_seconds: int = max(
        1, int(os.getenv("VVOICE_FULL_TRANSCRIPTION_MAX_SECONDS", "1800"))
    )
    full_transcription_timeout_seconds: int = max(
        1, int(os.getenv("VVOICE_FULL_TRANSCRIPTION_TIMEOUT_SECONDS", "1800"))
    )
    full_transcription_decode_timeout_seconds: int = max(
        1, int(os.getenv("VVOICE_FULL_TRANSCRIPTION_DECODE_TIMEOUT_SECONDS", "300"))
    )
    full_transcription_max_parts: int = max(
        1, int(os.getenv("VVOICE_FULL_TRANSCRIPTION_MAX_PARTS", "512"))
    )
    full_transcription_max_source_sample_rate: int = max(
        8000, int(os.getenv("VVOICE_FULL_TRANSCRIPTION_MAX_SOURCE_SAMPLE_RATE", "192000"))
    )
    full_transcription_max_source_channels: int = max(
        1, int(os.getenv("VVOICE_FULL_TRANSCRIPTION_MAX_SOURCE_CHANNELS", "8"))
    )
    vad_split_seconds: float = float(os.getenv("VVOICE_VAD_SPLIT_SECONDS", "30"))
    cpu_models: tuple[str, ...] = tuple(
        model.strip() for model in os.getenv("VVOICE_CPU_MODELS", "").split(",") if model.strip()
    )


settings = Settings()
