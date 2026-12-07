"""Spike S3c follow-up — per-case first tool picks, scored against ACCEPTABLE first steps (not one label).

    uv run python -m spikes.s3c_picks [none low medium]
"""
import asyncio, os, statistics, json, sys
from collections import Counter
from openai import AsyncOpenAI
from dotenv import load_dotenv
from spikes.s3c_luna_effort import call as _call, FILLER, SYSTEM, CASES, usd, cost
OK = [
 {"list_events","search_events"}, {"suggest_time","list_events"}, {"search_threads"}, {"search_contacts"},
 {"search_events","list_events"}, {"create_event","suggest_time","list_events"},  # or a clarifying question
 {"search_events","list_events"}, {"search_threads"}, {"search_threads","search_contacts"}, set(),
]
load_dotenv(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
RUNS = 6
async def call(*a, **k):
    try:
        return await _call(*a, **k)
    except Exception as e:
        return {"usage": None, "done": 0, "text": f"API-ERROR {type(e).__name__}", "calls": [], "first_any": None, "first_text": None}
async def main():
    c = AsyncOpenAI(api_key=os.environ["OPENAI_API_KEY"], max_retries=0)
    await call(c, "none", SYSTEM, input="สวัสดี")
    summ = {}
    for effort in sys.argv[1:] or ("none", "low", "medium"):
        print("##", effort)
        tot = ok = clar = 0; fa = []; ft = []; cst = []; rs_t = []
        for (utt, exp), acc in zip(CASES, OK):
            picks = Counter(); notes = []
            for _ in range(RUNS):
                r = await call(c, effort, SYSTEM + FILLER, input=utt)
                names = {x.name for x in r["calls"]}
                if r["usage"] is None:
                    bad = globals().setdefault("bad", []); bad.append((utt[:20], r["done"], r["text"][:40], [x.name for x in r["calls"]])); picks["INCOMPLETE"] += 1; tot += 1; notes.append("INCOMPLETE"); continue
                i, ca, o, rs = cost(r["usage"]); cst.append(usd(i, ca, o)); rs_t.append(rs)
                fa.append(r["first_any"] or r["done"])
                if r["text"].strip() and exp: ft.append(r["first_text"])
                picks["+".join(sorted(names)) or "-"] += 1
                tot += 1
                if exp is None:
                    ok += not names
                elif names and names <= acc:
                    ok += 1
                elif not names and exp == "create_event" and r["text"].strip() and not r["text"].startswith("API-ERROR"):
                    ok += 1; clar += 1
                elif not names:
                    notes.append(r["text"].strip()[:70])
                else:
                    notes.append("BAD:" + "+".join(sorted(names)))
            print(f"  {utt[:30]:32} " + "  ".join(f"{k}×{v}" for k, v in picks.most_common()) + (f"   !! {notes}" if notes else ""))
        s = sorted(fa)
        summ[effort] = dict(ok=f"{ok}/{tot}", clarify=clar, first_out_med=round(statistics.median(fa)), p90=round(s[int(len(s)*.9)-1]),
                            first_spoken_med=round(statistics.median(ft)), reasoning=round(statistics.mean(rs_t),1), usd_step1=round(statistics.mean(cst),6))
        print(json.dumps(summ[effort]))
if __name__ == "__main__":
    asyncio.run(main())
    print("incomplete:", globals().get("bad"))
