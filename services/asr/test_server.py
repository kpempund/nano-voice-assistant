"""Protocol tests for serve.py with a stand-in for the model (no GPU, no NeMo).

    uv run --no-project --with fastapi --with numpy --with httpx --with pytest pytest services/asr
"""

import base64

import numpy as np
from fastapi.testclient import TestClient

from serve import create_app

URL = "/v1/realtime"


class FakeModel:
    def __init__(self, text: str = "สวัสดี", fail: bool = False) -> None:
        self.text, self.fail = text, fail
        self.calls: list[np.ndarray] = []

    def __call__(self, samples: np.ndarray) -> str:
        self.calls.append(samples)
        if self.fail:
            raise RuntimeError("CUDA out of memory")
        return self.text


def append(value: int, count: int) -> dict:
    pcm = np.full(count, value, dtype="<i2").tobytes()
    return {"type": "input_audio_buffer.append", "audio": base64.b64encode(pcm).decode()}


def connect(model: FakeModel):
    return TestClient(create_app(model)).websocket_connect(URL, subprotocols=["realtime"])


def commit(ws) -> dict:
    ws.send_json({"type": "input_audio_buffer.commit"})
    assert ws.receive_json()["type"] == "input_audio_buffer.committed"
    return ws.receive_json()


def test_health():
    reply = TestClient(create_app(FakeModel())).get("/health")
    assert reply.json() == {"ok": True, "service": "typhoon-asr-realtime"}


def test_the_whole_utterance_is_transcribed_once_on_commit():
    model = FakeModel("พรุ่งนี้มีประชุมไหม")
    with connect(model) as ws:
        assert ws.receive_json()["type"] == "session.created"
        ws.send_json({"type": "session.update", "session": {
            "type": "transcription",
            "audio": {"input": {"format": {"type": "audio/pcm", "rate": 16000}}}}})
        assert ws.receive_json()["type"] == "session.updated"
        ws.send_json(append(16384, 1600))
        ws.send_json(append(-16384, 3200))
        done = commit(ws)

    assert done["type"] == "conversation.item.input_audio_transcription.completed"
    assert done["transcript"] == "พรุ่งนี้มีประชุมไหม"
    [samples] = model.calls
    assert samples.dtype == np.float32
    np.testing.assert_allclose(samples, [0.5] * 1600 + [-0.5] * 3200)


def test_audio_under_100ms_is_an_empty_transcript_without_running_the_model():
    model = FakeModel()
    with connect(model) as ws:
        ws.receive_json()
        ws.send_json(append(100, 1599))
        assert commit(ws)["transcript"] == ""
    assert model.calls == []


def test_a_sample_rate_other_than_16k_is_refused():
    with connect(FakeModel()) as ws:
        ws.receive_json()
        ws.send_json({"type": "session.update", "session": {
            "audio": {"input": {"format": {"type": "audio/pcm", "rate": 24000}}}}})
        error = ws.receive_json()
    assert error["type"] == "error" and error["error"]["code"] == "unsupported_audio_format"


def test_audio_that_is_not_base64_pcm16_is_refused():
    with connect(FakeModel()) as ws:
        ws.receive_json()
        ws.send_json({"type": "input_audio_buffer.append", "audio": "not base64!"})
        error = ws.receive_json()
    assert error["type"] == "error" and error["error"]["code"] == "invalid_audio"


def test_a_model_failure_is_reported_as_an_error_event():
    with connect(FakeModel(fail=True)) as ws:
        ws.receive_json()
        ws.send_json(append(100, 3200))
        error = commit(ws)
    assert error["type"] == "error"
    assert "CUDA out of memory" in error["error"]["message"]


def test_two_open_connections_keep_their_own_audio():
    model = FakeModel("x")
    client = TestClient(create_app(model))
    with client.websocket_connect(URL) as first, client.websocket_connect(URL) as second:
        first.receive_json()
        second.receive_json()
        first.send_json(append(1, 1600))
        second.send_json(append(2, 3200))
        assert commit(second)["transcript"] == "x"
        assert commit(first)["transcript"] == "x"
    assert [len(c) for c in model.calls] == [3200, 1600]
