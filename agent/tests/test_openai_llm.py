from nano.config import load_settings
from nano.providers.openai_llm import LLM_MODEL, make_llm

S = load_settings({"TOKENME_API_KEY": "k", "OPENAI_API_KEY": "o", "PAXA_API_KEY": "p"})


def test_llm_is_gpt_6_luna_on_openai_directly():
    llm = make_llm(S)
    assert LLM_MODEL == "gpt-6-luna" and llm.model == "gpt-6-luna"
    assert str(llm._client.base_url) == "https://api.openai.com/v1/"


def test_llm_disables_reasoning_because_tools_require_it():
    # S3b: with any other reasoning_effort, /v1/chat/completions rejects function tools (400)
    assert make_llm(S)._opts.reasoning_effort == "none"
