from nano.config import load_settings
from nano.providers.tokenme import make_llm, make_raw_tts, make_tokenme_client

S = load_settings({"TOKENME_API_KEY": "k"})


def test_client_has_base_url_and_custom_user_agent():
    c = make_tokenme_client(S)
    assert str(c.base_url) == "https://api.tokenme.limited/api/v1/"
    assert c.default_headers["User-Agent"] == "nano-voice-assistant/0.1.0"


def test_llm_uses_deepseek_flash():
    assert make_llm(S).model == "deepseek-ai/deepseek-v4.1-flash-1017"


def test_raw_tts_is_paxa_pcm_24k():
    t = make_raw_tts(S)
    assert t.model == "paxa/paxa-tts-flash-v2" and t.sample_rate == 24000


def test_raw_tts_requests_wav_because_tokenme_rejects_pcm():
    # S2: TokenMe returns 400 "response_format must be mp3, opus, or wav" for pcm
    assert make_raw_tts(S)._opts.response_format == "wav"


def test_make_tts_streams_via_thai_splitter():
    from livekit.agents import tts as lk_tts

    from nano.providers.tokenme import make_tts

    t = make_tts(S)
    assert isinstance(t, lk_tts.StreamAdapter) and t.capabilities.streaming
