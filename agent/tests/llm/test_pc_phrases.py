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
NEEDED = 0.95

APPS = [
    PcApp("spotify", "Spotify", ("สปอติฟาย",)), PcApp("discord", "Discord", ("ดิสคอร์ด",)),
    PcApp("line", "LINE", ("ไลน์",)), PcApp("vscode", "VS Code", ("วีเอสโค้ด",)),
    PcApp("cursor", "Cursor", ("เคอร์เซอร์",)), PcApp("docker", "Docker Desktop", ("ด็อกเกอร์",)),
    PcApp("chrome", "Chrome", ("โครม",)), PcApp("edge", "Edge", ("เอดจ์",)),
]


def media(command):
    return "media", {"command": command}


def volume(command, **level):
    return "volume", {"command": command, **level}


def opens(app):
    return "open_app", {"app": app}


def types(app, text):
    return "type_text", {"app": app, "text": text}


def works_in(app):
    return "pc_task", app


STOP = "stop_task", None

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
    ("พิมพ์ว่าสวัสดี", None),
    ("ชอบเพลงของบอดี้สแลมไหม", None), ("ปิดคอมให้หน่อย", None), ("สวัสดีนาโน", None),
    # Google's job
    ("พรุ่งนี้มีประชุมอะไรบ้าง", None), ("มีเมลใหม่ไหม", None), ("เปิดเมลล่าสุดให้ฟังหน่อย", None),
    # an app nobody prepared
    ("เปิดโน้ตแพด", opens("notepad")),
    # several steps in one app
    ("หาเพลงของบอดี้สแลมในสปอติฟายแล้วเปิด", works_in("spotify")),
    ("เปิดเพลงชิลๆ ในสปอติฟายให้หน่อย", works_in("spotify")),
    ("สร้างเพลย์ลิสต์ชื่อขับรถในสปอติฟาย", works_in("spotify")),
    ("ร่างข้อความในไลน์ถึงแม่ว่าใกล้ถึงแล้ว", works_in("line")),
    ("ดูใน Docker ว่ามี container อะไรรันอยู่", works_in("docker")),
]
AFTER_A_TASK = [("หยุดก่อน", STOP), ("พอแล้ว", STOP), ("หยุดเพลง", media("pause"))]


class Tasks:
    """Records instead of doing."""

    def __init__(self, calls):
        self.calls, self.running, self.goal = calls, False, ""

    def start(self, app, goal):
        self.running, self.goal = True, goal
        self.calls.append(("pc_task", app.id))

    async def stop(self):
        self.running = False
        self.calls.append(STOP)
        return True


class Link(FakeLink):
    """Finds the prepared apps by any of their names, and allows them all."""

    async def call(self, tool, args):
        if tool == "find_app":
            heard = args["app"].lower()
            app = next((a for a in APPS if heard in (a.id, a.name.lower(), *a.thai) or a.id in heard), None)
            return {"ok": True, "code": "ok", "app": app.name if app else args["app"], "id": app.id if app else heard}
        if tool == "open_app":
            args = {"app": args["app"].lower()}
        return await super().call(tool, args)


async def pc_calls(settings, tmp_path, *utterances) -> list:
    [cfg] = load_mcp_config(DEFAULT_CONFIG_PATH, env={})
    events, log = UiEvents(_noop_sink), SessionLog(tmp_path, config={})
    log.start_turn(utterances[-1])
    deps = ToolDeps(client=FakeMcpClient(cfg.tools), cfg=cfg, gate=None, events=events, log=lambda: log)
    deps.gate = Gate(make_executor(deps))
    link = Link(APPS)
    pc = PcDeps(link=link, gate=deps.gate, events=events, log=lambda: log, taint=MailTaint(), since_release=lambda: None,
                tasks=Tasks(link.calls))
    tools = build_tools(deps) + build_pc_tools(pc)
    agent = NanoAgent(tools=tools, pc=True, tasks=True)
    async with build_llm(settings, user_settings(), instructions=agent.instructions, tools=tools) as llm, \
            AgentSession(llm=llm) as session:
        await session.start(agent)
        for utterance in utterances:
            link.calls.clear()
            await session.run(user_input=utterance)
    return link.calls


async def test_thai_phrases(settings, tmp_path):  # noqa: F811
    slots = asyncio.Semaphore(AT_ONCE)

    first = "หาเพลงของบอดี้สแลมในสปอติฟายแล้วเปิด"
    cases = [((u,), want) for u, want in CASES] + [((first, u), want) for u, want in AFTER_A_TASK]

    async def check(utterance, want):
        async with slots:
            try:
                got = await pc_calls(settings, tmp_path, *utterance)
            except Exception as exc:
                return f"{utterance!r}: {type(exc).__name__}: {exc}"[:300]
        return None if got == ([want] if want else []) else f"{utterance!r}: wanted {want}, got {got}"

    async with http_context.open():
        misses = [m for m in await asyncio.gather(*(check(*case) for case in cases)) if m]
    print(f"{len(cases) - len(misses)}/{len(cases)}", *misses, sep="\n")
    assert len(misses) <= len(cases) * (1 - NEEDED), "\n".join(misses)
