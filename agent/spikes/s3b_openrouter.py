"""Spike S3b — S3 re-run against OpenRouter models (tool choice + TTFT).

    uv run python -m spikes.s3b_openrouter [model ...]
"""

from __future__ import annotations

import asyncio
import os
import statistics
import sys
from collections import Counter

from dotenv import load_dotenv
from openai import AsyncOpenAI

from spikes.common import now_ms
from spikes.s3_llm import CASES, SYSTEM, TOOLS

MODELS = ["google/gemma-4-26b-a4b-it:free", "google/gemma-4-26b-a4b-it"]


EXTRA: dict | None = None
TOKEN_PARAM: dict = {"max_tokens": 400}


async def run_once(client: AsyncOpenAI, model: str, utterance: str):
    t0 = now_ms()
    first_any = ttft = None
    tool = None
    reasoning = False
    text: list[str] = []
    stream = await client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": utterance}],
        tools=TOOLS,
        stream=True,
        **TOKEN_PARAM,
        extra_body=EXTRA,
    )
    async for chunk in stream:
        if not chunk.choices:
            continue
        d = chunk.choices[0].delta
        extra = d.model_extra or {}
        if extra.get("reasoning") or extra.get("reasoning_content") or extra.get("reasoning_details"):
            reasoning = True
            first_any = first_any or now_ms() - t0
        if d.content or d.tool_calls:
            ttft = ttft or now_ms() - t0
            first_any = first_any or ttft
        if d.content:
            text.append(d.content)
        for tc in d.tool_calls or []:
            if tc.function and tc.function.name and tool is None:
                tool = tc.function.name
    return ttft or (now_ms() - t0), first_any, tool, reasoning, "".join(text)


async def bench(client: AsyncOpenAI, model: str) -> None:
    print(f"\n### {model}")
    try:
        await run_once(client, model, "สวัสดี")  # warm-up
    except Exception as e:  # noqa: BLE001
        print(f"unavailable — {type(e).__name__}: {str(e)[:200]}")
        return
    ttfts, errors, correct, reasoning_seen, rows, greet = [], 0, 0, False, [], ""
    for utt, expected in CASES:
        picks = []
        for _ in range(3):
            try:
                ttft, _, tool, reasoning, text = await run_once(client, model, utt)
            except Exception as e:  # noqa: BLE001
                errors += 1
                picks.append(f"ERR:{type(e).__name__}")
                continue
            ttfts.append(ttft)
            picks.append(tool)
            reasoning_seen |= reasoning
            if expected is None:
                greet = text
        maj = Counter(picks).most_common(1)[0][0]
        ok = maj == expected
        correct += ok
        rows.append((utt, expected, maj, picks, ok))
    if ttfts:
        s = sorted(ttfts)
        print(f"accuracy {correct}/10 · median TTFT {statistics.median(s):.0f} ms · p90 {s[max(0, int(len(s) * 0.9) - 1)]:.0f} ms · min {s[0]:.0f} · max {s[-1]:.0f} · errors {errors} · reasoning seen: {'y' if reasoning_seen else 'n'}")
    print("| utterance | expected | majority | runs | ok |\n|---|---|---|---|---|")
    for utt, exp, maj, picks, ok in rows:
        print(f"| {utt} | {exp} | {maj} | {picks} | {'✓' if ok else '✗'} |")
    print(f"no-tool reply: {greet!r}")


async def main() -> None:
    load_dotenv(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
    global EXTRA, TOKEN_PARAM
    if os.environ.get("S3B_PROVIDER") == "openai":  # direct OpenAI: S3B_PROVIDER=openai [OPENAI_EFFORT=none|low|...]
        client = AsyncOpenAI(api_key=os.environ["OPENAI_API_KEY"], max_retries=0)
        TOKEN_PARAM = {"max_completion_tokens": 400}
        if eff := os.environ.get("OPENAI_EFFORT"):
            EXTRA = {"reasoning_effort": eff}
            print(f"openai reasoning_effort={eff}")
    else:
        client = AsyncOpenAI(
            api_key=os.environ["OPENROUTER_API_KEY"],
            base_url="https://openrouter.ai/api/v1",
            max_retries=0,
        )
    if os.environ.get("OR_PROVIDER_SORT"):  # e.g. latency | throughput | price
        EXTRA = {"provider": {"sort": os.environ["OR_PROVIDER_SORT"]}}
        print(f"provider routing: {EXTRA}")
    for m in sys.argv[1:] or MODELS:
        await bench(client, m)


if __name__ == "__main__":
    asyncio.run(main())
