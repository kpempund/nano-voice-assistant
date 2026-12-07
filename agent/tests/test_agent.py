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
