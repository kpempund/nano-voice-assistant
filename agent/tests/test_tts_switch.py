import asyncio

from livekit.agents import tts

from nano.api_client import UserSettings
from nano.config import Settings, load_settings
from nano.providers.tts_switch import SwitchableTTS, build_tts
from nano.tts.paxa_direct import PaxaTTS
from nano.tts.wayu import WayuTTS

S = Settings(openai_api_key="k", paxa_api_key="p", wayu_url="http://wayu:8002")


def test_build_tts_follows_the_settings():
    assert isinstance(build_tts(S, UserSettings()), PaxaTTS)
    built = build_tts(S, UserSettings(tts_provider="wayu"))
    # Wayu speaks whole pieces of text, so it goes behind the Thai clause splitter
    assert isinstance(built, tts.StreamAdapter) and built.capabilities.streaming
    assert built.provider == "wayu" and built.sample_rate == 24000
    assert isinstance(built._wrapped_tts, WayuTTS)
    assert built._wrapped_tts._url == "http://wayu:8002"


def test_build_tts_speaks_with_the_chosen_voice():
    assert build_tts(S, UserSettings(paxa_voice="nomyen"))._voice == "nomyen"
    built = build_tts(S, UserSettings(tts_provider="wayu", wayu_voice="m_mid_warm"))
    assert built._wrapped_tts._voice == "m_mid_warm"


async def test_switch_rebuilds_only_when_the_engine_in_use_changes_voice():
    built = []

    def build(user):
        built.append(FakeTTS(user.tts_provider))
        return built[-1]

    s = SwitchableTTS(build, UserSettings())
    s.switch(UserSettings(wayu_voice="m_mid_warm"))  # Paxa is speaking: nothing to rebuild
    assert len(built) == 1
    s.switch(UserSettings(paxa_voice="nomyen", wayu_voice="m_mid_warm"))
    await asyncio.sleep(0)
    assert len(built) == 2 and built[0].closed
    s.switch(UserSettings(tts_provider="wayu", paxa_voice="nomyen", wayu_voice="m_mid_warm"))
    s.switch(UserSettings(tts_provider="wayu", paxa_voice="kaprao", wayu_voice="m_mid_warm"))
    assert len(built) == 3
    await s.aclose()


def test_wayu_url_comes_from_the_environment():
    env = {"OPENAI_API_KEY": "o", "PAXA_API_KEY": "p"}
    assert load_settings(env).wayu_url == "http://127.0.0.1:8002"
    assert load_settings({**env, "WAYU_URL": "http://w:1"}).wayu_url == "http://w:1"


class FakeTTS(tts.TTS):
    def __init__(self, name):
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=True), sample_rate=24000, num_channels=1
        )
        self.name, self.closed = name, False

    @property
    def provider(self):
        return self.name

    def synthesize(self, text, *, conn_options=None):
        return (self.name, "synthesize", text)

    def stream(self, *, conn_options=None):
        return (self.name, "stream")

    async def aclose(self):
        self.closed = True


async def test_switch_replaces_closes_and_keeps_forwarding_events():
    built = []

    def build(user):
        built.append(FakeTTS(user.tts_provider))
        return built[-1]

    s = SwitchableTTS(build, UserSettings(tts_provider="paxa"))
    errors = []
    s.on("error", errors.append)
    assert s.capabilities.streaming and s.sample_rate == 24000
    assert s.stream() == ("paxa", "stream")

    s.switch(UserSettings(tts_provider="paxa"))  # same choice: nothing to rebuild
    assert len(built) == 1

    s.switch(UserSettings(tts_provider="wayu"))
    await asyncio.sleep(0)
    assert s.provider == "wayu" and s.stream() == ("wayu", "stream")
    assert s.synthesize("ก") == ("wayu", "synthesize", "ก")
    assert built[0].closed
    built[1].emit("error", "boom")
    assert errors == ["boom"]
    await s.aclose()
    assert built[1].closed
