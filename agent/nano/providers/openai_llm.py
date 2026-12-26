"""OpenAI LLM stage: gpt-6-luna on the Responses API, reasoning effort "low" (S3c).

Why Responses: on /v1/chat/completions gpt-6-luna accepts function tools only with
reasoning_effort="none"; "low" with tools works only on /v1/responses (S3b, S3c).
"""

from __future__ import annotations

from livekit.plugins import openai as lk_openai
from openai.types import Reasoning

from nano.config import Settings

LLM_MODEL = "gpt-6-luna"
REASONING_EFFORT = "low"
MAX_OUTPUT_TOKENS = 500  # spoken replies are short; this also bounds reasoning tokens
# reasoning counts as output: with 500 a high effort would run out before saying anything
_MAX_OUTPUT_BY_EFFORT = {"medium": 2_000, "high": 8_000, "xhigh": 25_000, "max": 25_000}


def make_llm(
    settings: Settings, *, model: str = LLM_MODEL, effort: str = REASONING_EFFORT,
    use_websocket: bool = True
) -> lk_openai.responses.LLM:
    return lk_openai.responses.LLM(
        model=model,
        api_key=settings.openai_api_key,
        reasoning=Reasoning(effort=effort),
        max_output_tokens=_MAX_OUTPUT_BY_EFFORT.get(effort, MAX_OUTPUT_TOKENS),
        # Don't let OpenAI keep the conversation (calendar and mail content): the full context is
        # sent each turn instead of a previous_response_id.
        store=False,
        use_websocket=use_websocket,
    )
