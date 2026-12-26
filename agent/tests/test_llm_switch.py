import asyncio

from livekit.agents import llm

from nano.api_client import UserSettings
from nano.config import Settings
from nano.providers.claude_code import ClaudeCodeLLM
from nano.providers.llm_switch import SwitchableLLM, build_llm

S = Settings(openai_api_key="k", paxa_api_key="p")


def test_build_llm_follows_the_settings():
    a = build_llm(S, UserSettings(openai_model="gpt-6.2-sol", efforts={"gpt-6.2-sol": "high"}), instructions="i", tools=[])
    assert a.model == "gpt-6.2-sol" and a._opts.reasoning.effort == "high"
    assert a._opts.max_output_tokens > 500  # room for reasoning before the reply
    b = build_llm(
        S, UserSettings(llm_provider="claude_code", claude_model="claude-opus-5-6",
                        efforts={"claude-opus-5-6": "max"}),
        instructions="i", tools=[],
    )
    assert isinstance(b, ClaudeCodeLLM) and b.model == "claude-opus-5-6"
    assert b._options().effort == "max"


class FakeLLM(llm.LLM):
    def __init__(self, name):
        super().__init__()
        self.name, self.closed, self.warmed = name, False, False

    @property
    def model(self):
        return self.name

    def chat(self, **kw):
        return (self.name, kw["chat_ctx"])

    def prewarm(self, *, loop=None):
        self.warmed = True

    async def aclose(self):
        self.closed = True


async def test_switch_replaces_warms_and_closes_and_keeps_forwarding_events():
    built = []

    def build(user):
        built.append(FakeLLM(user.claude_model))
        return built[-1]

    s = SwitchableLLM(build, UserSettings(claude_model="a"))
    errors = []
    s.on("error", errors.append)
    assert s.chat(chat_ctx=1) == ("a", 1)
    s.switch(UserSettings(claude_model="b"))
    await asyncio.sleep(0)
    assert s.model == "b" and s.chat(chat_ctx=2) == ("b", 2)
    assert built[0].closed and built[1].warmed
    built[1].emit("error", "boom")
    assert errors == ["boom"]
    await s.aclose()
    assert built[1].closed
