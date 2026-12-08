from __future__ import annotations

from contextlib import nullcontext
from dataclasses import replace
from io import BytesIO

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from vvoice import main
from vvoice.audio import StreamingPcmDecoder


MODEL = "zipformer-en-streaming"
SPEAKER_MODEL = "speaker-campplus-zh-en"
HTTP_PATH = f"/v1/audio/streaming/transcriptions?model={MODEL}"
WS_PATH = f"/v1/audio/streaming/ws?model={MODEL}"
client = TestClient(main.app)


@pytest.fixture
def streaming_runtime(monkeypatch):
    monkeypatch.setattr(main, "settings", replace(main.settings, streaming_max_seconds=1, max_upload_mb=1))
    monkeypatch.setattr(main, "online_session", lambda *_: nullcontext((object(), object())))
    monkeypatch.setattr(main, "feed_online_chunk", lambda *_: None)
    monkeypatch.setattr(main, "finish_online_stream", lambda *_: {"text": "streamed"})


@pytest.mark.parametrize("transport", ["http", "websocket"])
@pytest.mark.parametrize("with_speaker", [False, True])
def test_streaming_only_passes_saved_audio_to_speaker_attribution(
    monkeypatch, streaming_runtime, transport, with_speaker,
):
    speaker_calls = []

    def attribute(samples, rate, model, threshold):
        speaker_calls.append((samples.copy(), rate, model))
        return {"identified": True}

    monkeypatch.setattr(main, "_speaker_block", attribute)
    pcm = np.array([100, 200, 300], dtype="<i2").tobytes()
    pieces = [pcm[:2], pcm[2:]]
    query = f"&speaker_model={SPEAKER_MODEL}" if with_speaker else ""
    if transport == "http":
        response = client.post(HTTP_PATH + query, content=iter(pieces))
        assert response.status_code == 200
        result = response.json()
    else:
        with client.websocket_connect(WS_PATH + query) as socket:
            for piece in pieces:
                socket.send_bytes(piece)
            socket.send_json({"type": "finish"})
            result = socket.receive_json()
        assert result["type"] == "final"
    assert result["text"] == "streamed"
    assert ("speaker" in result) is with_speaker
    if with_speaker:
        (samples, rate, model), = speaker_calls
        np.testing.assert_array_equal(samples, np.array([100, 200, 300], dtype=np.float32) / 32768)
        assert (rate, model) == (16000, SPEAKER_MODEL)
    else:
        assert speaker_calls == []


@pytest.mark.parametrize("transport", ["http", "websocket"])
@pytest.mark.parametrize("size, limit, max_seconds", [(32002, "duration", 1), (1024 * 1024 + 1, "byte", 60)])
def test_streaming_rejects_over_limit_audio(monkeypatch, streaming_runtime, transport, size, limit, max_seconds):
    monkeypatch.setattr(main, "settings", replace(main.settings, streaming_max_seconds=max_seconds))
    data = bytes(size)
    pieces = [data[:size // 2], data[size // 2:]]
    detail = f"streaming audio exceeds the {limit} limit"
    if transport == "http":
        response = client.post(HTTP_PATH, content=iter(pieces))
        assert response.status_code == 413
        assert response.json() == {"detail": detail}
    else:
        with client.websocket_connect(WS_PATH) as socket:
            for piece in pieces:
                socket.send_bytes(piece)
            assert socket.receive_json() == {"type": "error", "detail": detail}
            with pytest.raises(WebSocketDisconnect) as closed:
                socket.receive_json()
            assert closed.value.code == 4413


@pytest.mark.parametrize("frames, status", [(16000, 200), (16001, 413)])
def test_buffered_audio_checks_duration_after_decoding(streaming_runtime, frames, status):
    encoded = BytesIO()
    sf.write(encoded, np.zeros(frames, dtype=np.int16), 16000, format="FLAC")
    response = client.post(HTTP_PATH + "&format=auto", content=encoded.getvalue())
    assert response.status_code == status
    if status == 200:
        assert response.json()["duration"] == 1
    else:
        assert response.json()["detail"] == "streaming audio exceeds the duration limit"


def test_pcm_sample_split_across_chunks_counts_toward_duration():
    decoder = StreamingPcmDecoder(sample_rate=2, max_seconds=1)
    assert list(decoder.feed(b"\x01")) == []
    first, = decoder.feed(b"\x00\x02")
    second, = decoder.feed(b"\x00")
    np.testing.assert_array_equal([first[0], second[0]], np.array([1, 2], dtype=np.float32) / 32768)
    assert decoder.duration == 1
