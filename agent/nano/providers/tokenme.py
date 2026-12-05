"""TokenMe (OpenAI-compatible) clients for the LLM and TTS stages.

TokenMe's firewall rejects the OpenAI SDK's default User-Agent, so every
request goes through one client that sets ``settings.user_agent``.
"""

from __future__ import annotations

import openai
from livekit.agents import tts as lk_tts
from livekit.plugins import openai as lk_openai

from nano.config import Settings
from nano.tts.thai_tokenizer import ThaiSentenceTokenizer

LLM_MODEL = "deepseek-ai/deepseek-v4.1-flash-1017"
TTS_MODEL = "paxa/paxa-tts-flash-v2"
TTS_VOICE = "kaprao"


def make_tokenme_client(settings: Settings) -> openai.AsyncOpenAI:
    return openai.AsyncOpenAI(
        base_url=settings.tokenme_base_url,
        api_key=settings.tokenme_api_key,
        default_headers={"User-Agent": settings.user_agent},
        max_retries=0,
    )


def make_llm(settings: Settings) -> lk_openai.LLM:
    return lk_openai.LLM(model=LLM_MODEL, client=make_tokenme_client(settings))


def make_raw_tts(
    settings: Settings, *, response_format: str = "wav", sample_rate: int = 24000
) -> lk_openai.TTS:
    return lk_openai.TTS(
        model=TTS_MODEL,
        voice=TTS_VOICE,
        response_format=response_format,
        sample_rate=sample_rate,
        client=make_tokenme_client(settings),
    )


def make_tts(settings: Settings) -> lk_tts.StreamAdapter:
    """Paxa TTS behind a Thai-aware sentence splitter (the plugin itself is non-streaming)."""
    return lk_tts.StreamAdapter(tts=make_raw_tts(settings), sentence_tokenizer=ThaiSentenceTokenizer())
