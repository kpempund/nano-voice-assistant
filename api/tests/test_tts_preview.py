"""POST /tts/preview with the two engines stood in for by an httpx mock transport."""

import dataclasses
import io
import json
import wave

import httpx
import pytest
from fastapi.testclient import TestClient

from nano_api.app import create_app

PCM = bytes(range(200)) * 2


class Engines:
    def __init__(self, reply=None, error: Exception | None = None) -> None:
        self.requests, self.reply, self.error = [], reply, error

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.error:
            raise self.error
        return self.reply or httpx.Response(200, content=PCM)


@pytest.fixture
def preview(settings):
    def make(engines: Engines, *, key: str = "pxa_test") -> TestClient:
        app = create_app(dataclasses.replace(settings, paxa_api_key=key, wayu_url="http://wayu:8002/"))
        app.state.preview_transport = httpx.MockTransport(engines)
        return TestClient(app)

    return make


def test_paxa_speaks_the_fixed_sentence_in_the_voice(preview):
    engines = Engines(httpx.Response(200, content=b"RIFFpaxa"))
    reply = preview(engines).post("/tts/preview", json={"engine": "paxa", "voice": "nomyen"})
    assert (reply.status_code, reply.headers["content-type"], reply.content) == (200, "audio/wav", b"RIFFpaxa")
    [sent] = engines.requests
    assert str(sent.url) == "https://api.paxalabs.com/v1/tts"
    assert sent.headers["authorization"] == "Bearer pxa_test"
    assert json.loads(sent.content) == {
        "text": "สวัสดีค่ะ นี่คือเสียงของนาโนค่ะ",
        "voice": "nomyen",
        "model": "paxa-tts-flash-v2",
        "format": "wav",
    }


def test_wayu_audio_comes_back_as_a_wav(preview):
    engines = Engines()
    reply = preview(engines).post("/tts/preview", json={"engine": "wayu", "voice": "m_mid_warm"})
    assert reply.status_code == 200 and reply.headers["content-type"] == "audio/wav"
    with wave.open(io.BytesIO(reply.content)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (24000, 1, 2)
        assert w.readframes(w.getnframes()) == PCM
    [sent] = engines.requests
    assert str(sent.url) == "http://wayu:8002/v1/tts"
    assert json.loads(sent.content) == {"text": "สวัสดีครับ นี่คือเสียงของนาโนครับ", "voice": "m_mid_warm"}


def test_without_a_key_paxa_is_not_called(preview):
    engines = Engines()
    reply = preview(engines, key="").post("/tts/preview", json={"engine": "paxa", "voice": "kaprao"})
    assert (reply.status_code, reply.json()["detail"]) == (503, "PAXA_API_KEY is not set")
    assert engines.requests == []


def test_a_refusal_names_the_reason_and_not_the_key(preview):
    engines = Engines(httpx.Response(402, json={"title": "insufficient_credits"}))
    reply = preview(engines).post("/tts/preview", json={"engine": "paxa", "voice": "kaprao"})
    assert reply.status_code == 502
    assert "insufficient_credits" in reply.json()["detail"] and "pxa_test" not in reply.text


@pytest.mark.parametrize("engine,voice", [("paxa", "kaprao"), ("wayu", "f_young_warm")])
@pytest.mark.parametrize("error", [httpx.ConnectError("no route"), httpx.ReadTimeout("slow")])
def test_an_engine_that_cannot_be_reached_is_reported(preview, engine, voice, error):
    reply = preview(Engines(error=error)).post("/tts/preview", json={"engine": engine, "voice": voice})
    assert reply.status_code == 502 and engine in reply.json()["detail"].lower()


def test_wayu_off_says_how_to_start_it(preview):
    """It takes about 1.7 GB of RAM, so docker compose leaves it off by default."""
    engines = Engines(error=httpx.ConnectError("no route"))
    reply = preview(engines).post("/tts/preview", json={"engine": "wayu", "voice": "f_young_warm"})
    assert "The Nano app starts it" in reply.json()["detail"]


@pytest.mark.parametrize(
    "body",
    [
        {"engine": "paxa", "voice": "m_mid_warm"},
        {"engine": "wayu", "voice": "kaprao"},
        {"engine": "piper", "voice": "kaprao"},
        {"engine": "paxa", "voice": "kaprao", "text": "อ่านข้อความนี้"},
        {"engine": "paxa"},
    ],
)
def test_bad_requests_reach_no_engine(preview, body):
    engines = Engines()
    assert preview(engines).post("/tts/preview", json=body).status_code == 422
    assert engines.requests == []


@pytest.mark.parametrize("headers", [{"content-type": "text/plain"}, {}])
def test_a_post_that_skips_the_cors_preflight_spends_nothing(preview, headers):
    engines = Engines()
    body = json.dumps({"engine": "paxa", "voice": "kaprao"}).encode()
    reply = preview(engines).post("/tts/preview", content=body, headers=headers)
    assert reply.status_code in (415, 422) and engines.requests == []
