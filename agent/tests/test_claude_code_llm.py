"""ClaudeCodeLLM against a scripted CLI process (no network, no login)."""

import asyncio

import pytest
from claude_agent_sdk import AssistantMessage, ResultMessage, StreamEvent, SystemMessage, TextBlock
from livekit.agents import APIConnectionError, APIStatusError, llm
from livekit.agents.types import APIConnectOptions
from mcp.server.lowlevel import Server

from nano.providers import claude_code
from nano.providers.claude_code import ClaudeCodeLLM, _Process, is_pause, locked_options, render_prompt
from nano.speech_style import polite

NO_RETRY = APIConnectOptions(max_retry=0)


def event(kind, **data):
    return StreamEvent(uuid="u", session_id="s", event={"type": kind, **data})


def text(value):
    return [
        event("content_block_start", index=0, content_block={"type": "text", "text": ""}),
        event("content_block_delta", index=0, delta={"type": "text_delta", "text": value}),
        event("content_block_stop", index=0),
    ]


def tool(call_id, name, args, index=1):
    return [
        event("content_block_start", index=index,
              content_block={"type": "tool_use", "id": call_id, "name": f"mcp__nano__{name}"}),
        event("content_block_delta", index=index,
              delta={"type": "input_json_delta", "partial_json": args}),
        event("content_block_stop", index=index),
    ]


def builtin(call_id, name, index=1):
    return [
        event("content_block_start", index=index,
              content_block={"type": "tool_use", "id": call_id, "name": name}),
        event("content_block_stop", index=index),
    ]


STOP = [event("message_stop")]


def result(**kw):
    return ResultMessage(**{
        "subtype": "success", "duration_ms": 1, "duration_api_ms": 1, "is_error": False,
        "num_turns": 1, "session_id": "s", "usage": {"input_tokens": 2, "output_tokens": 3}, **kw,
    })


class FakeProcess:
    """`turns[n]` is played on the n-th prompt; more messages can be fed by the test."""

    def __init__(self, *turns):
        self.turns = list(turns)
        self.prompts: list[str] = []
        self.interrupts = 0
        self.alive = True
        self.closed = False
        self.queue: asyncio.Queue = asyncio.Queue()

    def feed(self, *messages):
        for m in messages:
            self.queue.put_nowait(m)

    async def ready(self):
        pass

    async def send(self, prompt):
        self.prompts.append(prompt)
        self.feed(*self.turns.pop(0))

    async def interrupt(self):
        self.interrupts += 1
        self.feed(result(subtype="error_during_execution", is_error=True))

    async def next(self):
        m = await self.queue.get()
        if isinstance(m, BaseException):
            raise m
        return m

    async def close(self):
        self.closed = True


def make(*processes):
    engine = ClaudeCodeLLM(model="claude-haiku-5-5", instructions="persona")
    waiting = list(processes)
    engine._start_process = lambda: waiting.pop(0)
    return engine


def ctx_with(*users):
    ctx = llm.ChatContext.empty()
    ctx.add_message(role="system", content="persona")
    for u in users:
        ctx.add_message(role="user", content=u)
    return ctx


async def step(engine, ctx, **kw):
    said, calls = "", []
    async with engine.chat(chat_ctx=ctx, conn_options=NO_RETRY, **kw) as stream:
        async for chunk in stream:
            if chunk.delta:
                said += chunk.delta.content or ""
                calls += chunk.delta.tool_calls
    return said, calls


def add_output(ctx, call, output):
    ctx.items.append(llm.FunctionCall(call_id=call.call_id, name=call.name, arguments=call.arguments))
    ctx.items.append(llm.FunctionCallOutput(
        call_id=call.call_id, name=call.name, output=output, is_error=False))


async def test_follow_up_turn_sends_only_the_new_words():
    p = FakeProcess([*text("สวัสดีครับ"), *STOP, result()], [*text("ครับ"), *STOP, result()])
    engine, ctx = make(p), ctx_with("หวัดดี")
    assert await step(engine, ctx) == ("สวัสดีครับ", [])
    ctx.add_message(role="assistant", content="สวัสดีครับ")
    ctx.add_message(role="user", content="ขอบคุณ")
    await step(engine, ctx)
    assert p.prompts == ["หวัดดี", "ขอบคุณ"]


async def test_tool_call_goes_to_livekit_and_its_output_back_to_the_open_request():
    p = FakeProcess([
        *text("ขอเช็คครับ"), *tool("c1", "get_events", '{"d":1}'),
        *tool("c2", "get_events", "", 2), *STOP,
    ])
    engine, ctx = make(p), ctx_with("พรุ่งนี้มีอะไร")
    said, calls = await step(engine, ctx)
    assert said == "ขอเช็คครับ"
    assert [(c.call_id, c.name, c.arguments) for c in calls] == [
        ("c1", "get_events", '{"d":1}'), ("c2", "get_events", "{}")]

    request = engine._result("c1")  # what the CLI's MCP call awaits
    assert not request.done()
    for c in calls:
        add_output(ctx, c, f"out-{c.call_id}")
    p.feed(*text("มีสองนัดครับ"), *STOP, result())
    assert await step(engine, ctx) == ("มีสองนัดครับ", [])
    assert await request == ("out-c1", False)
    assert await engine._result("c2") == ("out-c2", False)  # asked for after it was delivered
    assert len(p.prompts) == 1 and p.interrupts == 0


async def test_interruption_during_a_tool_reports_the_output_with_the_next_words():
    p = FakeProcess([*tool("c1", "confirm_pending_action", "{}"), *STOP],
                    [*text("ครับ"), *STOP, result()])
    engine, ctx = make(p), ctx_with("ยืนยัน")
    _, [call] = await step(engine, ctx)
    request = engine._result("c1")
    add_output(ctx, call, "ส่งอีเมลแล้ว")
    ctx.add_message(role="user", content="เดี๋ยวก่อน")
    await step(engine, ctx)
    assert p.interrupts == 1
    assert (await request)[1] is True
    assert "ส่งอีเมลแล้ว" in p.prompts[1] and p.prompts[1].endswith("เดี๋ยวก่อน")


async def test_interrupted_reply_ends_the_turn_and_says_what_was_heard():
    p = FakeProcess(text("กาลครั้งหนึ่งนานมาแล้ว"), [*text("ครับ"), *STOP, result()])
    engine, ctx = make(p), ctx_with("เล่านิทาน")
    async with engine.chat(chat_ctx=ctx, conn_options=NO_RETRY) as stream:
        await anext(stream)  # then the user barges in
    ctx.items.append(llm.ChatMessage(role="assistant", content=["กาลครั้ง"], interrupted=True))
    ctx.add_message(role="user", content="พอแล้ว")
    assert (await step(engine, ctx))[0] == "ครับ"
    assert p.interrupts == 1
    assert "ถึงแค่: กาลครั้ง\n" in p.prompts[1]


async def test_no_tool_calls_leave_when_livekit_forbids_them():
    p = FakeProcess([*tool("c1", "get_events", "{}"), *STOP, *text("ตอบเลยครับ"), *STOP, result()])
    engine = make(p)
    request = engine._result  # resolved with an error so the model answers
    assert await step(engine, ctx_with("x"), tool_choice="none") == ("ตอบเลยครับ", [])
    assert (await request("c1"))[1] is True


async def test_reply_instructions_reach_the_cli_as_a_system_note():
    p = FakeProcess([*text("เรียบร้อยครับ"), *STOP, result()])
    ctx = ctx_with()
    ctx.add_message(role="system", content="บอกผู้ใช้ว่าเสร็จแล้ว")
    await step(make(p), ctx)
    assert "คำสั่งระบบ: บอกผู้ใช้ว่าเสร็จแล้ว" in p.prompts[0] and "persona" not in p.prompts[0]


async def test_dead_process_is_replaced_and_gets_the_whole_conversation():
    first = FakeProcess([*text("สวัสดีครับ"), *STOP, result()], [EOFError("gone")])
    second = FakeProcess([*text("ครับ"), *STOP, result()])
    engine, ctx = make(first, second), ctx_with("ผมชื่อต้น")
    await step(engine, ctx)
    ctx.add_message(role="assistant", content="สวัสดีครับ")
    ctx.add_message(role="user", content="ผมชื่ออะไร")
    with pytest.raises(APIConnectionError):
        await step(engine, ctx)
    assert (await step(engine, ctx))[0] == "ครับ"
    assert "ผู้ใช้: ผมชื่อต้น\nนาโน: สวัสดีครับ" in second.prompts[0]
    assert second.prompts[0].endswith("ผมชื่ออะไร")
    await engine.aclose()
    assert first.closed and second.closed


@pytest.mark.parametrize("error,status", [("authentication_failed", 401), ("rate_limit", 429)])
async def test_cli_notice_is_an_error_not_speech(error, status):
    notice = AssistantMessage(content=[TextBlock(text="Not logged in")], model="x", error=error)
    engine = make(FakeProcess([notice, result(is_error=True, result="Not logged in")]))
    with pytest.raises(APIStatusError) as exc:
        await step(engine, ctx_with("x"))
    assert exc.value.status_code == status and exc.value.retryable is False


async def test_silent_cli_times_out(monkeypatch):
    monkeypatch.setattr(claude_code, "MESSAGE_TIMEOUT_S", 0.05)
    p = FakeProcess([])
    with pytest.raises(APIConnectionError):
        await step(make(p), ctx_with("x"))


async def test_refuses_tools_that_are_not_nanos(monkeypatch):
    class Client:
        def __init__(self, options): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *a): ...
        async def receive_messages(self):
            yield SystemMessage(subtype="init", data={"tools": ["mcp__nano__get_events", "Bash"]})
            await asyncio.Event().wait()

    monkeypatch.setattr(claude_code, "ClaudeSDKClient", Client)
    p = _Process(None, {"mcp__nano__get_events"})
    await p.ready()
    with pytest.raises(APIStatusError, match="Bash"):
        await p.next()
    await p.close()
    assert not p.alive


def test_cli_is_locked_down(monkeypatch):
    o = ClaudeCodeLLM(model="claude-opus-5-6", instructions="persona")._options()
    assert (o.model, o.tools, o.setting_sources) == ("claude-opus-5-6", ["Read", "Glob", "Grep", "WebSearch", "WebFetch"], [])
    assert o.system_prompt.startswith("persona\n")
    assert set(o.tools) <= set(o.allowed_tools)
    assert o.strict_mcp_config and o.permission_mode == "dontAsk"
    assert {"no-session-persistence", "no-chrome"} <= o.extra_args.keys()
    assert o.env["ANTHROPIC_API_KEY"] == ""  # never bill an API key by accident


def test_secrets_stay_unreadable():
    denied = ClaudeCodeLLM(model="m", instructions="persona")._options().disallowed_tools
    assert {"Read(//**/.env)", "Read(//**/.ssh/**)"} <= set(denied)
    assert not {"Read", "Glob", "Grep"} & set(denied)


async def test_the_process_accepts_the_look_tools_and_no_other(monkeypatch):
    seen = {}
    monkeypatch.setattr(claude_code, "_Process", lambda options, allowed: seen.update(allowed=allowed))
    ClaudeCodeLLM(model="m", instructions="persona")._start_process()
    assert seen["allowed"] == {"Read", "Glob", "Grep", "WebSearch", "WebFetch"}


async def test_file_tools_run_in_the_cli_and_the_reply_goes_on():
    p = FakeProcess([
        *text("ขอดูให้ครับ"), *builtin("b1", "Glob"), *STOP,
        *text("เจอแล้วครับ"), *STOP, result(),
    ])
    engine = make(p)
    assert await step(engine, ctx_with("หาไฟล์")) == ("ขอดูให้ครับ เจอแล้วครับ", [])
    assert not engine._pending and not engine._results


async def test_a_page_opens_freely_until_something_private_was_read():
    engine = ClaudeCodeLLM(model="m", instructions="persona")
    [matcher] = engine._options().hooks["PreToolUse"]
    assert matcher.on_failure == "block"

    async def use(name):
        out = await matcher.hooks[0]({"tool_name": name}, "t", None)
        return out.get("hookSpecificOutput", {}).get("permissionDecision", "go")

    assert [await use("WebSearch"), await use("WebFetch"), await use("WebFetch")] == ["go"] * 3
    assert engine._taint.active and not engine._taint.private  # a page may carry instructions too
    assert [await use("Read"), await use("WebSearch"), await use("WebFetch")] == ["go", "go", "deny"]
    engine._taint.clear()  # the user spoke
    assert await use("WebFetch") == "go"


async def pieces(engine, ctx):
    """The reply as it is spoken: each piece is said without waiting for the next."""
    said = [""]
    async with engine.chat(chat_ctx=ctx, conn_options=NO_RETRY) as stream:
        async for chunk in stream:
            if is_pause(chunk):
                said.append("")
            elif chunk.delta:
                said[-1] += chunk.delta.content or ""
    return said


async def test_what_it_says_before_a_search_does_not_wait_for_the_result():
    p = FakeProcess([*text("ขอค้นให้ครับ"), *builtin("b1", "WebSearch"), *builtin("b2", "WebFetch", 2), *STOP])
    engine = make(p)
    heard = []
    async with engine.chat(chat_ctx=ctx_with("ค้นเว็บ"), conn_options=NO_RETRY) as stream:
        async for chunk in stream:
            if chunk.delta:
                heard.append(chunk.delta.content)
            if is_pause(chunk):
                p.feed(*text("เจอแล้วครับ"), *STOP, result())  # only now does the search end
    assert "".join(filter(None, heard)) == "ขอค้นให้ครับ เจอแล้วครับ" and heard.count(None) == 1


@pytest.mark.parametrize("name,words", [("WebSearch", "ขอค้นให้สักครู่ค่ะ"), ("Grep", "ขอดูในเครื่องให้สักครู่ค่ะ")])
async def test_a_silent_search_is_announced_once(name, words):
    p = FakeProcess([*builtin("b1", name), *STOP, *builtin("b2", name), *STOP, *text("เจอแล้วค่ะ"), *STOP, result()],
                    [*text("ค่ะ"), *STOP, result()])
    engine, ctx = make(p), ctx_with("หา")
    engine._polite = lambda t: polite(t, "ค่ะ")
    assert await pieces(engine, ctx) == [words, " เจอแล้วค่ะ"]
    ctx.add_message(role="assistant", content=f"{words} เจอแล้วค่ะ")
    ctx.add_message(role="user", content="ขอบคุณ")
    await pieces(engine, ctx)
    assert p.prompts[1] == "ขอบคุณ"  # its own words are not sent back to it


async def test_a_search_after_another_tool_is_not_announced_again():
    p = FakeProcess([*text("ขอเช็คครับ"), *tool("c1", "get_events", "{}"), *STOP])
    engine, ctx = make(p), ctx_with("x")
    _, [call] = await step(engine, ctx)
    add_output(ctx, call, "out")
    p.feed(*builtin("b1", "WebSearch"), *STOP, *text("ได้แล้วครับ"), *STOP, result())
    assert await pieces(engine, ctx) == ["ได้แล้วครับ"]


async def test_only_nanos_tools_leave_when_the_model_mixes_them():
    p = FakeProcess([*builtin("b1", "Read"), *tool("c1", "get_events", "{}", 2), *STOP])
    engine = make(p)
    _, calls = await step(engine, ctx_with("x"))
    assert [c.call_id for c in calls] == ["c1"] and engine._pending == {"c1"}


def test_prompt_is_just_the_words_when_nothing_else_happened():
    assert render_prompt([llm.ChatMessage(role="user", content=["สวัสดี"])], fresh=True) == "สวัสดี"


def test_the_cli_sees_nothing_of_the_users_own_claude(tmp_path, monkeypatch):
    monkeypatch.setenv("SESSIONS_DIR", str(tmp_path / "data" / "sessions"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "mine"))
    options = locked_options(model="m", effort="low", instructions="", server_name="nano",
                             server=Server("nano"), tool_names=["a"], max_turns=1)
    assert options.setting_sources == []
    assert options.strict_mcp_config is True
    assert options.tools == []
    assert options.env["CLAUDE_CONFIG_DIR"] == str(tmp_path / "data" / "claude")
