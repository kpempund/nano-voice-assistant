import asyncio
import json
import threading

import httpx2 as httpx
import pytest

from pc_control.__main__ import read_token
from tests.conftest import TOKEN

AUTH = {"Authorization": f"Bearer {TOKEN}"}


async def post(base_url, headers):
    async with httpx.AsyncClient() as http:
        return (await http.post(f"{base_url}/mcp", json={}, headers=headers)).status_code


def body(result):
    return json.loads(result.content[0].text)


async def test_no_or_wrong_token_is_401(base_url):
    assert await post(base_url, {}) == 401
    assert await post(base_url, {"Authorization": "Bearer wrong"}) == 401
    assert await post(base_url, {"Authorization": "Bearer ผิด".encode()}) == 401


async def test_a_web_page_is_refused_even_with_the_token(base_url):
    assert await post(base_url, {**AUTH, "Origin": "http://localhost:5173"}) == 403


async def test_a_foreign_host_name_is_refused(base_url):
    assert await post(base_url, {**AUTH, "Host": "evil.example"}) in (403, 421)


async def test_docker_may_connect_by_its_name_for_this_machine(base_url):
    port = base_url.rsplit(":", 1)[1]
    status = await post(base_url, {**AUTH, "Host": f"host.docker.internal:{port}"})
    assert status not in (401, 403, 421)


async def test_list_apps(open_session):
    async with open_session() as session:
        out = body(await session.call_tool("list_apps", {}))
    assert out["ok"] is True
    assert out["apps"][0] == {
        "id": "spotify", "name": "Spotify", "thai": ["สปอติฟาย", "สปอทิฟาย", "สปอตติฟาย"],
    }


async def test_each_tool_reaches_its_action(open_session, fake_actions):
    async with open_session() as session:
        for name, args in [("find_app", {"app": "line", "use": "task"}), ("allow_app", {"id": "x", "use": "open"}),
                           ("open_app", {"app": "line"}), ("media", {"command": "pause"}),
                           ("volume", {"command": "set", "level": 30}), ("type_text", {"app": "line", "text": "ก"})]:
            assert body(await session.call_tool(name, args)) == {"ok": True, "code": "ok"}
    assert fake_actions.calls == [
        ("find_app", "line", "task"), ("allow_app", "x", "open"),
        ("open_app", "line"), ("media", "pause"), ("volume", "set", 30), ("type_text", "line", "ก")]


async def test_a_failed_action_is_a_result_not_an_exception(open_session, fake_actions):
    fake_actions.error = OSError("boom")
    async with open_session() as session:
        assert body(await session.call_tool("media", {"command": "pause"})) == {"ok": False, "code": "failed"}


async def test_giving_up_on_a_call_stops_the_action(open_session, fake_actions):
    fake_actions.block = threading.Event()
    async with open_session() as session:
        call = asyncio.create_task(session.call_tool("type_text", {"app": "line", "text": "ก"}))
        while not fake_actions.calls:
            await asyncio.sleep(0.02)
        call.cancel()
        assert await asyncio.to_thread(fake_actions.cancelled.wait, 3)


async def test_the_log_never_contains_typed_text(open_session, caplog):
    caplog.set_level("DEBUG")
    async with open_session() as session:
        await session.call_tool("type_text", {"app": "line", "text": "ความลับ"})
    assert "type_text" in caplog.text
    assert "ความลับ" not in caplog.text


@pytest.mark.parametrize("env", [{}, {"NANO_PC_TOKEN": ""}, {"NANO_PC_TOKEN": "short"}])
def test_refuses_to_start_without_a_real_token(env):
    with pytest.raises(SystemExit):
        read_token(env)


def test_accepts_a_long_token():
    assert read_token({"NANO_PC_TOKEN": f" {TOKEN} "}) == TOKEN


async def test_pausing_does_not_wait_for_a_slow_app(open_session, fake_actions):
    opening = threading.Event()
    fake_actions.block, fake_actions.blocks = opening, "open_app"
    async with open_session() as session:
        call = asyncio.create_task(session.call_tool("open_app", {"app": "line"}))
        while not fake_actions.calls:
            await asyncio.sleep(0.02)
        assert body(await asyncio.wait_for(session.call_tool("media", {"command": "pause"}), 3))["ok"]
        opening.set()
        assert body(await call)["ok"]


async def test_giving_up_on_a_sound_command_leaves_typing_alone(open_session, fake_actions):
    fake_actions.block, fake_actions.blocks = threading.Event(), "media"
    async with open_session() as session:
        call = asyncio.create_task(session.call_tool("media", {"command": "pause"}))
        while not fake_actions.calls:
            await asyncio.sleep(0.02)
        call.cancel()
        await asyncio.sleep(0.3)
        assert not fake_actions.cancelled.is_set()
        fake_actions.block.set()
