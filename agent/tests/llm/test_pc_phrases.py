"""Does the model pick the right PC action for what people really say? Opt-in: pytest -m llm.

Nothing touches a PC: a stand-in records the calls. NANO_TEST_LLM picks the model, as in test_behaviour.
"""

import asyncio

import pytest

from nano.gate import Gate
from nano.main import NanoAgent
from nano.mcp.config import DEFAULT_CONFIG_PATH, load_mcp_config
from nano.pc.link import PcApp
from nano.pc.quick import MailTaint, PcDeps, build_pc_tools
from nano.providers.llm_switch import build_llm
from nano.session_log import SessionLog
from nano.tools import ToolDeps, build_tools, make_executor
from nano.ui_events import UiEvents
from livekit.agents import AgentSession
from livekit.agents.utils import http_context
from tests.llm.test_behaviour import FakeMcpClient, _noop_sink, settings, user_settings  # noqa: F401
from tests.test_pc_quick import FakeLink

pytestmark = pytest.mark.llm

AT_ONCE = 5
NEEDED = 38

APPS = [
    PcApp("spotify", "Spotify", ("สปอติฟาย",), True), PcApp("discord", "Discord", ("ดิสคอร์ด",), True),
    PcApp("line", "LINE", ("ไลน์",), True), PcApp("vscode", "VS Code", ("วีเอสโค้ด",), True),
    PcApp("cursor", "Cursor", ("เคอร์เซอร์",), True), PcApp("docker", "Docker Desktop", ("ด็อกเกอร์",), False),
    PcApp("chrome", "Chrome", ("โครม",), False), PcApp("edge", "Edge", ("เอดจ์",), False),
]


def media(command):
    return "media", {"command": command}


def volume(command, **level):
    return "volume", {"command": command, **level}


def opens(app):
    return "open_app", {"app": app}


def types(app, text):
    return "type_text", {"app": app, "text": text}


CASES = [
    ("หยุดเพลง", media("pause")), ("หยุดเพลงก่อน", media("pause")), ("ปิดเพลงให้หน่อย", media("pause")),
    ("พอสเพลงแป๊บนึง", media("pause")), ("เล่นเพลงต่อ", media("play")), ("เปิดเพลงต่อเลย", media("play")),
    ("เพลงถัดไป", media("next")), ("ข้ามเพลงนี้ไป", media("next")), ("ไม่ชอบเพลงนี้ เปลี่ยนเพลง", media("next")),
    ("ย้อนกลับไปเพลงที่แล้ว", media("previous")),
    ("เบาเสียงหน่อย", volume("down")), ("ลดเสียงลงนิดนึง", volume("down")), ("ดังไป", volume("down")),
    ("เพิ่มเสียงหน่อย", volume("up")), ("เสียงเบาไป", volume("up")),
    ("ปรับเสียงเป็นห้าสิบ", volume("set", level=50)), ("เอาเสียงสามสิบเปอร์เซ็นต์", volume("set", level=30)),
    ("ปิดเสียงคอม", volume("mute")), ("เปิดเสียงกลับมา", volume("unmute")),
    ("เปิดสปอติฟาย", opens("spotify")), ("เปิดวีเอสโค้ดให้หน่อย", opens("vscode")),
    ("ขอดูดิสคอร์ดหน่อย", opens("discord")), ("สลับไปไลน์", opens("line")), ("เปิดเคอร์เซอร์", opens("cursor")),
    ("เปิดด็อกเกอร์", opens("docker")), ("เปิดโครม", opens("chrome")), ("เปิดเบราว์เซอร์เอดจ์", opens("edge")),
    ("พิมพ์ในวีเอสโค้ดว่า สวัสดีครับ", types("vscode", "สวัสดีครับ")),
    ("พิมพ์ในไลน์ว่า เดี๋ยวถึงแล้ว", types("line", "เดี๋ยวถึงแล้ว")),
    ("ช่วยพิมพ์ในดิสคอร์ดว่า ประชุมบ่ายสอง", types("discord", "ประชุมบ่ายสอง")),
    ("ในเคอร์เซอร์พิมพ์ว่า แก้บั๊กหน้าแรก", types("cursor", "แก้บั๊กหน้าแรก")),
    # nothing on the PC
    ("พิมพ์ว่าสวัสดี", None), ("เปิดโน้ตแพด", None), ("หาเพลงของบอดี้สแลมในสปอติฟายแล้วเปิด", None),
    ("ชอบเพลงของบอดี้สแลมไหม", None), ("ปิดคอมให้หน่อย", None), ("สวัสดีนาโน", None),
    # Google's job
    ("พรุ่งนี้มีประชุมอะไรบ้าง", None), ("มีเมลใหม่ไหม", None), ("เปิดเมลล่าสุดให้ฟังหน่อย", None),
]


async def pc_calls(settings, tmp_path, utterance) -> list:
    [cfg] = load_mcp_config(DEFAULT_CONFIG_PATH, env={})
    events, log = UiEvents(_noop_sink), SessionLog(tmp_path, config={})
    log.start_turn(utterance)
    deps = ToolDeps(client=FakeMcpClient(cfg.tools), cfg=cfg, gate=None, events=events, log=lambda: log)
    deps.gate = Gate(make_executor(deps))
    link = FakeLink(APPS)
    pc = PcDeps(link=link, gate=deps.gate, events=events, log=lambda: log, taint=MailTaint(), since_release=lambda: None)
    tools = build_tools(deps) + build_pc_tools(pc)
    agent = NanoAgent(tools=tools, pc=True)
    async with build_llm(settings, user_settings(), instructions=agent.instructions, tools=tools) as llm, \
            AgentSession(llm=llm) as session:
        await session.start(agent)
        await session.run(user_input=utterance)
    # the program refuses apps that are not on its list, so trying one touches nothing
    known = {a.id for a in APPS}
    return [c for c in link.calls if c[0] != "open_app" or c[1]["app"] in known]


async def test_forty_thai_phrases(settings, tmp_path):  # noqa: F811
    slots = asyncio.Semaphore(AT_ONCE)

    async def check(utterance, want):
        async with slots:
            try:
                got = await pc_calls(settings, tmp_path, utterance)
            except Exception as exc:
                return f"{utterance!r}: {type(exc).__name__}: {exc}"[:300]
        return None if got == ([want] if want else []) else f"{utterance!r}: wanted {want}, got {got}"

    async with http_context.open():
        misses = [m for m in await asyncio.gather(*(check(*case) for case in CASES)) if m]
    print(f"{len(CASES) - len(misses)}/{len(CASES)}", *misses, sep="\n")
    assert len(CASES) == 40
    assert len(CASES) - len(misses) >= NEEDED, "\n".join(misses)
