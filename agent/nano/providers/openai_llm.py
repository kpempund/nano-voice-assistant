"""OpenAI LLM stage (design D-LLM, revised after S3b): gpt-6-luna called directly."""

from __future__ import annotations

import openai
from livekit.plugins import openai as lk_openai

from nano.config import Settings

LLM_MODEL = "gpt-6-luna"


def make_llm(settings: Settings) -> lk_openai.LLM:
    # S3b: on /v1/chat/completions gpt-6-luna accepts function tools only with
    # reasoning_effort="none"; the livekit plugin doesn't know this model, so set it explicitly.
    return lk_openai.LLM(
        model=LLM_MODEL,
        reasoning_effort="none",
        client=openai.AsyncOpenAI(api_key=settings.openai_api_key, max_retries=0),
    )
