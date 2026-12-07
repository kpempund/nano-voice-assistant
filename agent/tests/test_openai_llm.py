from livekit.plugins import openai as lk_openai

from nano.config import load_settings
from nano.providers.openai_llm import LLM_MODEL, make_llm

S = load_settings({"TOKENME_API_KEY": "k", "OPENAI_API_KEY": "o", "PAXA_API_KEY": "p"})


def test_llm_is_gpt_6_luna_on_the_responses_api():
    llm = make_llm(S)
    assert isinstance(llm, lk_openai.responses.LLM)
    assert LLM_MODEL == "gpt-6-luna" and llm.model == "gpt-6-luna"
    assert llm.provider == "api.openai.com"


def test_llm_uses_low_reasoning_effort():
    # S3c: "low" with tools works only on /v1/responses (chat completions needs "none")
    assert make_llm(S)._opts.reasoning.effort == "low"


def test_llm_does_not_store_conversations_at_openai():
    assert make_llm(S)._opts.store is False


def test_llm_output_is_bounded():
    assert make_llm(S)._opts.max_output_tokens == 500


def test_llm_can_use_plain_https_instead_of_the_websocket():
    llm = make_llm(S, use_websocket=False)
    assert llm._ws is None and str(llm._client.base_url) == "https://api.openai.com/v1/"
