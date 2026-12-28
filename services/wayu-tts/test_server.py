"""HTTP tests for serve.py with a stand-in for the model (no GPU, no torch).

    uv run --no-project --with fastapi --with numpy --with httpx --with pytest pytest services/wayu-tts
"""

import numpy as np
from fastapi.testclient import TestClient

from serve import create_app, model_folder


class FakeModel:
    def __init__(self, audio: np.ndarray) -> None:
        self.audio, self.calls = audio, []

    def __call__(self, text: str, voice: str | None) -> np.ndarray:
        self.calls.append((text, voice))
        return self.audio


def client(model: FakeModel) -> TestClient:
    return TestClient(create_app(model))


def test_returns_the_audio_as_pcm16_at_24k():
    model = FakeModel(np.array([0.0, 0.5, -1.0, 2.0], dtype=np.float32))
    reply = client(model).post("/v1/tts", json={"text": " สวัสดีครับ "})
    assert reply.status_code == 200
    assert reply.headers["content-type"] == "audio/pcm"
    assert reply.headers["x-sample-rate"] == "24000"
    assert np.frombuffer(reply.content, dtype="<i2").tolist() == [0, 16383, -32767, 32767]
    assert model.calls == [("สวัสดีครับ", None)]


def test_text_with_nothing_to_say_is_a_short_silence():
    # LiveKit treats an empty reply as a failed synthesis and retries it
    reply = client(FakeModel(np.zeros(0, dtype=np.float32))).post("/v1/tts", json={"text": "🙂"})
    assert reply.status_code == 200
    samples = np.frombuffer(reply.content, dtype="<i2")
    assert len(samples) == 2400 and not samples.any()


def test_rejects_empty_and_oversized_text():
    model = FakeModel(np.zeros(1, dtype=np.float32))
    for body in ({"text": "   "}, {"text": "ก" * 1001}, {}):
        assert client(model).post("/v1/tts", json=body).status_code == 422, body
    assert model.calls == []


def test_the_request_names_the_voice():
    model = FakeModel(np.zeros(1, dtype=np.float32))
    assert client(model).post("/v1/tts", json={"text": "ก", "voice": "m_mid_warm"}).status_code == 200
    assert model.calls == [("ก", "m_mid_warm")]


def test_rejects_a_voice_the_model_does_not_have():
    model = FakeModel(np.zeros(1, dtype=np.float32))
    for voice in ("kaprao", ""):
        assert client(model).post("/v1/tts", json={"text": "ก", "voice": voice}).status_code == 422, voice
    assert model.calls == []


def test_health():
    reply = client(FakeModel(np.zeros(1))).get("/health")
    assert reply.json() == {"ok": True, "service": "wayu-tts"}


def test_the_model_is_downloaded_only_when_it_is_not_there():
    asked = []

    def download(_repo, revision, local_files_only=False):
        asked.append(local_files_only)
        if local_files_only and not there:
            raise FileNotFoundError  # what huggingface_hub's own error derives from
        return "folder"

    there = True
    assert model_folder(download) == "folder" and asked == [True]
    asked.clear()
    there = False
    assert model_folder(download) == "folder" and asked == [True, False]
