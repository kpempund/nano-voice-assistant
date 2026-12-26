"""Spike S6 — time to speech per model and effort, through Nano's own LLM classes.

    uv run python -m spikes.s6_effort claude_code|openai [--runs 2] [--parallel 6] [--only TEXT]

Real persona and tool schemas, canned tool results (no Google, no ASR, no TTS). A time is when the
first clause is complete and would go to the TTS. Needs OPENAI_API_KEY / a signed-in Claude CLI.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import statistics
import tempfile
import time
from pathlib import Path

from livekit.agents import llm
from livekit.agents.utils import http_context

from nano.api_client import UserSettings
from nano.config import load_settings
from nano.main import NanoAgent
from nano.providers.llm_switch import build_llm
from nano.tools import build_tools
from nano.tts.thai_tokenizer import split_thai_sentences
from tests.llm.test_behaviour import make_env

LEVELS = ["low", "medium", "high", "xhigh", "max"]
MODELS = {
    "openai": {"gpt-6-luna": ["none", *LEVELS], "gpt-6.2-sol": LEVELS, "gpt-6.1-terra": ["none", *LEVELS]},
    "claude_code": dict.fromkeys(["claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6"], LEVELS),
}
TURNS = ["สวัสดีครับนาโน", "พรุ่งนี้มีประชุมอะไรบ้าง", "มีอีเมลจากพี่บอสเมื่อวานไหม",
         "วันศุกร์บ่ายว่างไหม", "ขอบคุณครับ"]
MAX_TOOL_STEPS = 3


async def step(engine, ctx, tools, t0, **kw):
    """One model call: (text, tool calls, when its first clause could be spoken)."""
    text, calls, clause_at = "", [], None
    async with engine.chat(chat_ctx=ctx, tools=tools, **kw) as stream:
        async for chunk in stream:
            if chunk.delta:
                text += chunk.delta.content or ""
                calls += chunk.delta.tool_calls or []
                if clause_at is None and len(split_thai_sentences(text)) > 1:
                    clause_at = time.monotonic() - t0
    if text.strip() and clause_at is None:
        clause_at = time.monotonic() - t0
    return text, calls, clause_at


async def conversation(settings, provider, model, effort) -> list[dict]:
    _, deps = make_env(Path(tempfile.mkdtemp()))
    tools = build_tools(deps)
    agent = NanoAgent(tools=tools)
    user = UserSettings(llm_provider=provider, openai_model=model, claude_model=model,
                        efforts={model: effort})
    engine = build_llm(settings, user, instructions=agent.instructions, tools=tools)
    engine.prewarm()
    await asyncio.sleep(5)
    ctx = llm.ChatContext.empty()
    ctx.add_message(role="system", content=agent.instructions)
    rows = []
    try:
        for words in TURNS:
            ctx.add_message(role="user", content=words)
            t0, spoken, used = time.monotonic(), [], []
            for n in range(MAX_TOOL_STEPS + 1):
                kw = {"tool_choice": "none"} if n == MAX_TOOL_STEPS else {}
                text, calls, at = await step(engine, ctx, tools, t0, **kw)
                if text:
                    ctx.add_message(role="assistant", content=text)
                if at is not None:
                    spoken.append(at)
                if not calls:
                    break
                for c in calls:
                    used.append(c.name)
                    ctx.items.append(llm.FunctionCall(call_id=c.call_id, name=c.name, arguments=c.arguments))
                    ctx.items.append(llm.FunctionCallOutput(
                        call_id=c.call_id, name=c.name, output=await deps.client.call(c.name, {}), is_error=False))
            rows.append({"first": spoken[0] if spoken else None, "answer": at, "tools": used, "text": text})
    except Exception as exc:  # noqa: BLE001
        rows.append({"error": f"{type(exc).__name__}: {exc}"[:200]})
    finally:
        await engine.aclose()
    return rows


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("provider", choices=MODELS)
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--parallel", type=int, default=6)
    ap.add_argument("--only", default="")
    ap.add_argument("--out")
    a = ap.parse_args()
    logging.disable(logging.WARNING)
    settings, gate = load_settings(), asyncio.Semaphore(a.parallel)

    async def one(model, effort):
        async with gate:
            return await conversation(settings, a.provider, model, effort)

    jobs = {f"{m}/{e}": [] for m, es in MODELS[a.provider].items() for e in es if a.only in f"{m}/{e}"}
    async with http_context.open():
        # runs are the outer loop, so one slow minute at the provider does not hit a single row
        order = [k for _ in range(a.runs) for k in jobs]
        for key, rows in zip(order, await asyncio.gather(*(one(*k.split("/")) for k in order)), strict=True):
            jobs[key] += rows
    if a.out:
        Path(a.out).write_text(json.dumps(jobs, ensure_ascii=False, indent=1), encoding="utf-8")
    med = lambda xs: f"{statistics.median(xs):5.2f}" if xs else "    –"  # noqa: E731
    print("model/effort | chat: first speech | tool turn: first speech | answer | gap | max answer | n | errors")
    for key, rows in jobs.items():
        good = [r for r in rows if r.get("answer") is not None]
        chat, tool = ([r for r in good if bool(r["tools"]) is t] for t in (False, True))
        print(f"{key:28} {med([r['first'] for r in chat])} {med([r['first'] for r in tool])} "
              f"{med([r['answer'] for r in tool])} {med([r['answer'] - r['first'] for r in tool])} "
              f"{max([r['answer'] for r in tool], default=0):5.2f}  {len(chat)}+{len(tool)}  "
              f"{[r.get('error', 'no reply') for r in rows if r.get('answer') is None] or ''}")


if __name__ == "__main__":
    asyncio.run(main())
