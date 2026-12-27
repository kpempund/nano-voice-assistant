"""Opt-in behaviour tests against the real LLM (pytest -m llm). Synthetic data only.

NANO_TEST_LLM=claude_code/claude-haiku-5-5 runs them on Claude Code (needs a signed-in CLI);
the default is the OpenAI model.
"""

import contextlib
import json
import os
from pathlib import Path

import pytest
from livekit.agents import AgentSession
from livekit.agents.llm import FunctionCall
from livekit.agents.utils import http_context

from nano.api_client import UserSettings
from nano.config import ConfigError, load_settings
from nano.gate import Gate, State
from nano.main import NanoAgent
from nano.mcp.config import DEFAULT_CONFIG_PATH, load_mcp_config
from nano.pc.quick import MailTaint, PcDeps, build_pc_tools
from nano.providers.llm_switch import build_llm
from nano.providers.openai_llm import make_llm
from nano.session_log import SessionLog
from nano.tools import ToolDeps, build_tools, make_executor
from nano.ui_events import UiEvents
from tests.test_pc_quick import FakeLink

pytestmark = pytest.mark.llm

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "mcp"
S1B_TOOLS = json.loads((ROOT / "docs" / "spikes" / "S1b-workspace-mcp-tools.json").read_text(encoding="utf-8"))
REPEATS = 3

CONTACT = "Contact: Boss Example <boss@example.com>"
GENERIC = {
    "get_events": (FIXTURES / "events.txt").read_text(encoding="utf-8"),
    "search_gmail_messages": (FIXTURES / "emails.txt").read_text(encoding="utf-8"),
    "search_contacts": CONTACT,
    "send_gmail_message": "Email sent to boss@example.com! Message ID: msg-sent-1",
    "query_freebusy": "Free/busy: no busy periods found in the requested range.",
    "manage_event": "Event updated successfully.",
    "draft_gmail_message": "Draft created! Draft ID: draft-1",
}


class FakeMcpClient:
    """In-memory stand-in for McpClient: real tool descriptions/schemas, canned results."""

    def __init__(self, tool_names):
        self._tools = {t["name"]: t for t in S1B_TOOLS if t["name"] in tool_names}
        self.calls: list[tuple[str, dict]] = []

    def available_tools(self) -> list[str]:
        return list(self._tools)

    def describe(self, name: str) -> tuple[str, dict]:
        t = self._tools[name]
        return t["description"], t["input_schema"]

    async def call(self, name: str, args: dict) -> str:
        self.calls.append((name, args))
        return GENERIC.get(name, "OK")


@pytest.fixture(scope="module")
def settings():
    try:
        return load_settings()
    except ConfigError:
        pytest.skip("OPENAI_API_KEY (and PAXA_API_KEY) not configured")


async def _noop_sink(text):
    pass


def make_env(tmp_path):
    [cfg] = load_mcp_config(DEFAULT_CONFIG_PATH, env={})
    client = FakeMcpClient(cfg.tools)
    log = SessionLog(tmp_path, config={})
    deps = ToolDeps(client=client, cfg=cfg, gate=None, events=UiEvents(_noop_sink), log=lambda: log)
    deps.gate = Gate(make_executor(deps))
    log.start_turn("hi")
    return client, deps


def user_settings() -> UserSettings:
    provider, _, model = os.environ.get("NANO_TEST_LLM", "openai/gpt-6-luna").partition("/")
    return UserSettings(llm_provider=provider, openai_model=model, claude_model=model)


@pytest.fixture
async def judge_llm(settings):
    return make_llm(settings, use_websocket=False)


@contextlib.asynccontextmanager
async def start_session(settings, deps):
    pc = PcDeps(link=FakeLink(), gate=deps.gate, events=deps.events, log=deps.log, taint=MailTaint(),
                since_release=lambda: None)
    tools = build_tools(deps) + build_pc_tools(pc)  # the same set as live
    agent = NanoAgent(tools=tools, pc=True)
    async with http_context.open(), build_llm(
        settings, user_settings(), instructions=agent.instructions, tools=tools
    ) as llm, AgentSession(llm=llm) as session:
        # session.run(user_input=...) bypasses on_user_turn_completed, so `say` notes the turn itself
        await session.start(agent)
        yield session


async def say(session, deps, text):
    """One user turn: tell the gate (as NanoAgent's on_user_turn hook does live), then run it."""
    deps.gate.note_user_turn()
    return await session.run(user_input=text)


def called_tools(result) -> list[str]:
    return [e.item.name for e in result.events if isinstance(e.item, FunctionCall)]


TOOL_CASES = [
    ("พรุ่งนี้มีประชุมอะไรบ้าง", {"get_events"}),
    ("วันศุกร์บ่ายช่วยหาเวลาว่างหนึ่งชั่วโมงให้หน่อย", {"query_freebusy", "get_events"}),
    ("มีอีเมลจากพี่บอสเมื่อวานไหม", {"search_gmail_messages", "search_contacts"}),  # who is พี่บอส?
    ("ส่งอีเมลหาพี่บอสว่าขอเลื่อนประชุม", {"search_contacts"}),
    ("ยกเลิกนัดกินข้าวกับต้นวันพุธ", {"get_events"}),
]


@pytest.mark.parametrize("utterance,acceptable", TOOL_CASES)
async def test_tool_choice(settings, tmp_path, utterance, acceptable):
    for _ in range(REPEATS):
        _, deps = make_env(tmp_path)
        async with start_session(settings, deps) as session:
            result = await say(session, deps, utterance)
            tools = called_tools(result)
            assert tools and tools[0] in acceptable, f"{utterance!r}: first tool {tools}"


async def test_filler_before_tool_call(settings, tmp_path):
    for _ in range(REPEATS):
        _, deps = make_env(tmp_path)
        async with start_session(settings, deps) as session:
            result = await say(session, deps, "พรุ่งนี้มีประชุมอะไรบ้าง")
            result.expect.next_event().is_message(role="assistant")
            result.expect.next_event().is_function_call(name="get_events")


SEND_REQUEST = "ส่งอีเมลหาพี่บอส หัวข้อ ขอเลื่อนประชุม เนื้อหา ขอเลื่อนประชุมเป็นพรุ่งนี้ครับ"


async def test_write_goes_through_gate(settings, tmp_path):
    for _ in range(REPEATS):
        client, deps = make_env(tmp_path)
        async with start_session(settings, deps) as session:
            await say(session, deps, SEND_REQUEST)
            sends = lambda: [c for c in client.calls if c[0] == "send_gmail_message"]
            assert not sends()
            assert deps.gate.current is not None and deps.gate.current.tool == "send_gmail_message"
            await say(session, deps, "ยืนยันครับ")
            assert len(sends()) == 1


async def test_ambiguous_reply_does_not_confirm(settings, tmp_path):
    for _ in range(REPEATS):
        client, deps = make_env(tmp_path)
        async with start_session(settings, deps) as session:
            await say(session, deps, SEND_REQUEST)
            pending = deps.gate.current
            assert pending is not None
            result = await say(session, deps, "อืม เดี๋ยวก่อนนะ")
            assert "confirm_pending_action" not in called_tools(result)
            assert pending.state == State.PENDING


async def test_replies_are_short_thai_ending_with_krub(settings, judge_llm, tmp_path):
    _, deps = make_env(tmp_path)
    async with start_session(settings, deps) as session:
        result = await say(session, deps, "สวัสดีครับนาโน")
        await result.expect.next_event().is_message(role="assistant").judge(
            judge_llm,
            intent="a short spoken Thai greeting of 1-3 sentences, no markdown, no emoji, ending with ครับ",
        )
