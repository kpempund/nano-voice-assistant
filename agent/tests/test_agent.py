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
