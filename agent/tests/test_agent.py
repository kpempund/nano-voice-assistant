import pytest
from livekit.agents.llm import ChatContext, ChatMessage, StopResponse

from nano.main import NanoAgent


async def test_empty_turn_stops_response():
    with pytest.raises(StopResponse):
        await NanoAgent().on_user_turn_completed(
            ChatContext.empty(), ChatMessage(role="user", content=[" "])
        )


async def test_non_empty_turn_proceeds():
    assert (
        await NanoAgent().on_user_turn_completed(
            ChatContext.empty(), ChatMessage(role="user", content=["สวัสดีครับ"])
        )
        is None
    )


def test_server_prewarms_slow_imports():
    # S5: lazy numpy.fft import blocked the job's event loop for 11 s on the first turn.
    import sys

    from nano import main

    assert main.server.setup_fnc is main.prewarm
    main.prewarm(None)
    assert "numpy.fft" in sys.modules and "jiter" in sys.modules
    # the agent streams through the Responses API, not chat completions
    assert "openai.lib.streaming.responses" in sys.modules
    assert "openai.resources.responses" in sys.modules


def test_prewarm_loads_the_thai_dictionary():
    # Loaded lazily it blocked the event loop for 0.7 s in the middle of the first reply.
    from pythainlp.tokenize import word_dict_trie

    from nano import main

    word_dict_trie.cache_clear()
    main.prewarm(None)
    assert word_dict_trie.cache_info().currsize == 1


def test_asr_outage_fails_the_turn_not_the_session():
    # An unrecoverable STT error is counted by AgentSession and closes the session once the
    # count exceeds max_unrecoverable_errors (3 by default); an ASR outage must not do that.
    from nano import main

    opts = main.session_connect_options()
    assert opts.max_unrecoverable_errors >= 1000
    assert opts.stt_conn_options.max_retry == 0


async def test_user_turn_callback_fires_only_for_non_empty_turns():
    calls = []
    agent = NanoAgent(on_user_turn=lambda: calls.append(1))
    with pytest.raises(StopResponse):
        await agent.on_user_turn_completed(ChatContext.empty(), ChatMessage(role="user", content=[" "]))
    assert calls == []
    await agent.on_user_turn_completed(ChatContext.empty(), ChatMessage(role="user", content=["สวัสดีครับ"]))
    assert calls == [1]


async def test_tools_empty_when_google_down(tmp_path):
    import json

    from livekit.agents.llm.tool_context import get_raw_function_info

    from nano.config import Settings
    from nano.main import build_agent_tools
    from nano.session_log import SessionLog
    from nano.ui_events import UiEvents
    from tests.test_mcp_client import make_cfg

    sent: list[dict] = []

    async def sink(text):
        sent.append(json.loads(text))

    cfg = make_cfg("http://127.0.0.1:9/mcp")
    settings = Settings(openai_api_key="x", paxa_api_key="y", workspace_mcp_url=cfg.url)
    log = SessionLog(tmp_path, config={})
    tools, gate, client = await build_agent_tools(settings, cfg, events=UiEvents(sink), log=lambda: log)
    assert sorted(get_raw_function_info(t).name for t in tools) == [
        "cancel_pending_action", "confirm_pending_action",
    ]
    assert client.healthy is False
    health = [e for e in sent if e["type"] == "health"]
    assert health and health[-1]["component"] == "google" and health[-1]["ok"] is False


async def test_pc_control_works_without_google_and_mail_marks_the_turn(tmp_path):
    from livekit.agents.llm.tool_context import get_raw_function_info

    from nano.config import Settings
    from nano.main import build_agent_tools
    from nano.pc.quick import MailTaint
    from nano.session_log import SessionLog
    from nano.ui_events import UiEvents
    from tests.test_mcp_client import make_cfg
    from tests.test_pc_quick import FakeLink

    async def sink(text):
        pass

    cfg = make_cfg("http://127.0.0.1:9/mcp")
    log = SessionLog(tmp_path, config={})
    link = FakeLink()
    tools, gate, _ = await build_agent_tools(
        Settings(openai_api_key="x", paxa_api_key="y"), cfg, events=UiEvents(sink), log=lambda: log,
        pc=link, taint=MailTaint())
    assert sorted(get_raw_function_info(t).name for t in tools) == [
        "cancel_pending_action", "confirm_pending_action", "pc_quick",
    ]
    action = gate.propose(server="pc", tool="media", args={"command": "pause"}, summary_th="", details={})
    gate.note_user_turn()
    assert (await gate.confirm(action.id, decided_by="ui")).ok
    assert link.calls == [("media", {"command": "pause"})]


def test_google_tools_and_pc_quick_fit_the_flat_limit():
    from nano.mcp.config import DEFAULT_CONFIG_PATH, MAX_FLAT_TOOLS, load_mcp_config

    [cfg] = load_mcp_config(DEFAULT_CONFIG_PATH, env={})
    assert len(cfg.tools) + 1 <= MAX_FLAT_TOOLS
