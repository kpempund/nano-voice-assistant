"""Protocol tests for serve.py with a stand-in for the model (no GPU, no NeMo).

    uv run --no-project --with fastapi --with numpy --with httpx --with pytest pytest services/asr
"""

import base64
import os
import sys
from unittest.mock import MagicMock

import numpy as np
import pytest
from fastapi.testclient import TestClient

from serve import ModelHost, Worker, create_app, load_poopeyasr, load_typhoon, remembered

URL = "/v1/realtime"


class FakeModel:
    def __init__(self, text: str = "สวัสดี", fail: bool = False) -> None:
        self.text, self.fail = text, fail
        self.calls: list[np.ndarray] = []
        self.boosts: list[list[str]] = []

    def __call__(self, samples: np.ndarray, boost: list[str]) -> str:
        self.calls.append(samples)
        self.boosts.append(boost)
        if self.fail:
            raise RuntimeError("CUDA out of memory")
        return self.text


def append(value: int, count: int) -> dict:
    pcm = np.full(count, value, dtype="<i2").tobytes()
    return {"type": "input_audio_buffer.append", "audio": base64.b64encode(pcm).decode()}


def client(typhoon: FakeModel, **others: FakeModel) -> TestClient:
    return TestClient(create_app({"typhoon": typhoon, **others}))


def connect(typhoon: FakeModel, **others: FakeModel):
    return client(typhoon, **others).websocket_connect(URL, subprotocols=["realtime"])


def update(**transcription) -> dict:
    return {"type": "session.update", "session": {"audio": {"input": {
        "format": {"type": "audio/pcm", "rate": 16000}, "transcription": transcription}}}}


def commit(ws) -> dict:
    ws.send_json({"type": "input_audio_buffer.commit"})
    assert ws.receive_json()["type"] == "input_audio_buffer.committed"
    return ws.receive_json()


def test_health():
    reply = client(FakeModel()).get("/health")
    assert reply.json() == {"ok": True, "service": "asr", "models": ["typhoon"]}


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
    server = client(model)
    with server.websocket_connect(URL) as first, server.websocket_connect(URL) as second:
        first.receive_json()
        second.receive_json()
        first.send_json(append(1, 1600))
        second.send_json(append(2, 3200))
        assert commit(second)["transcript"] == "x"
        assert commit(first)["transcript"] == "x"
    assert [len(c) for c in model.calls] == [3200, 1600]


def test_the_session_picks_the_model_and_its_boost_words():
    typhoon, poopey = FakeModel("a"), FakeModel("b")
    with connect(typhoon, poopeyasr=poopey) as ws:
        ws.receive_json()
        ws.send_json(update(model="poopeyasr", boost=["ภูมิ", "spotify"]))
        assert ws.receive_json()["type"] == "session.updated"
        ws.send_json(append(100, 3200))
        assert commit(ws)["transcript"] == "b"
    assert typhoon.calls == [] and poopey.boosts == [["ภูมิ", "spotify"]]


def test_a_model_that_did_not_load_is_refused_and_not_replaced():
    typhoon = FakeModel("a")
    with connect(typhoon) as ws:
        ws.receive_json()
        ws.send_json(update(model="poopeyasr"))
        assert ws.receive_json()["error"]["code"] == "model_unavailable"
        ws.send_json(append(100, 3200))
        assert commit(ws)["error"]["code"] == "model_unavailable"
    assert typhoon.calls == []


def test_an_unknown_model_is_refused():
    with connect(FakeModel()) as ws:
        ws.receive_json()
        ws.send_json(update(model="whisper"))
        assert ws.receive_json()["error"]["code"] == "unknown_model"


def test_boost_that_is_not_a_list_of_strings_is_refused():
    with connect(FakeModel()) as ws:
        ws.receive_json()
        for bad in ("x", [1], {"a": 1}):
            ws.send_json(update(model="typhoon", boost=bad))
            assert ws.receive_json()["error"]["code"] == "invalid_boost"


def test_both_models_load_on_the_cpu(monkeypatch):
    """The GPU's memory is left to the voice model and the desktop."""
    nemo, poopeyasr = MagicMock(), MagicMock()
    for name, module in {
        "nemo": nemo,
        "nemo.collections": nemo.collections,
        "nemo.collections.asr": nemo.collections.asr,
        "nemo.utils": nemo.utils,
        "poopeyasr": poopeyasr,
        "huggingface_hub": MagicMock(),
    }.items():
        monkeypatch.setitem(sys.modules, name, module)

    load_typhoon()
    load_poopeyasr()

    assert nemo.collections.asr.models.ASRModel.restore_from.call_args.kwargs["map_location"] == "cpu"
    assert poopeyasr.load.call_args.kwargs["device"] == "cpu"


SILENCE = np.zeros(1600, dtype=np.float32)


def load_echo():  # these run in the worker process, so they must be importable
    return lambda samples, boost: f"{os.getpid()} {len(samples)} {boost}"


def load_failing():
    def transcribe(samples, boost):
        if boost:
            raise ValueError("bad audio")
        return "ok"

    return transcribe


def load_dying():
    def transcribe(samples, boost):
        if boost:
            os._exit(1)
        return "ok"

    return transcribe


def load_missing():
    raise FileNotFoundError("no weights")


def test_a_worker_runs_its_model_in_another_process():
    worker = Worker(load_echo)
    try:
        pid, count, boost = worker(SILENCE, ["ภูมิ"]).split(" ", 2)
    finally:
        worker.close()
    assert int(pid) != os.getpid()
    assert (count, boost) == ("1600", "['ภูมิ']")


def test_a_worker_reports_a_failed_utterance_and_keeps_working():
    worker = Worker(load_failing)
    try:
        with pytest.raises(RuntimeError, match="bad audio"):
            worker(SILENCE, ["x"])
        assert worker(SILENCE, []) == "ok"
    finally:
        worker.close()


def test_a_model_that_cannot_load_says_why():
    with pytest.raises(RuntimeError, match="no weights"):
        Worker(load_missing)


def test_the_host_keeps_one_model_and_starts_it_once(tmp_path):
    host = ModelHost({"typhoon": load_echo, "poopeyasr": load_echo}, tmp_path / "last")
    try:
        first = host.transcribe("typhoon", SILENCE, [])
        assert host.transcribe("typhoon", SILENCE, []) == first
        old = host.worker
        assert host.transcribe("poopeyasr", SILENCE, []) != first
        assert not old.alive() and host.worker.alive()
    finally:
        host.close()


def test_the_host_starts_a_model_again_after_its_process_died(tmp_path):
    host = ModelHost({"typhoon": load_dying}, tmp_path / "last")
    try:
        with pytest.raises(RuntimeError, match="typhoon stopped"):
            host.transcribe("typhoon", SILENCE, ["die"])
        assert host.transcribe("typhoon", SILENCE, []) == "ok"
    finally:
        host.close()


def test_the_model_used_last_is_the_one_to_start_with(tmp_path):
    last = tmp_path / "last"
    assert remembered(last, ["typhoon", "poopeyasr"]) == "typhoon"  # nothing used yet
    host = ModelHost({"typhoon": load_echo, "poopeyasr": load_echo}, last)
    try:
        host.transcribe("poopeyasr", SILENCE, [])
    finally:
        host.close()
    assert remembered(last, ["typhoon", "poopeyasr"]) == "poopeyasr"
    assert remembered(last, ["typhoon"]) == "typhoon"  # its weights are gone
