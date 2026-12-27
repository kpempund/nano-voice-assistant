"""The MCP tools of a task, and the questions they ask you before a risky step."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Literal

from mcp.server.mcpserver import Context, MCPServer
from pydantic import BaseModel

from pc_control.result import Result

MAX_NAME = 60

log = logging.getLogger("pc_control")
Run = Callable[..., Awaitable[Result]]


class Approve(BaseModel):
    ok: bool


async def _yes(ctx: Context, question: str) -> bool:
    try:
        answer = await ctx.elicit(question, Approve)
    except Exception as exc:  # the other side cannot answer questions, or went away
        log.info("no answer to a question: %s", type(exc).__name__)
        return False
    return answer.action == "accept" and answer.data.ok


def _press_question(verdict: Result) -> str:
    name, app = verdict.data["name"][:MAX_NAME], verdict.data["app"]
    return f'กด "{name}" ใน {app}' if name else f"กดปุ่มที่ไม่มีชื่อใน {app}"


def _write_question(verdict: Result) -> str:
    replace, enter = verdict.data.get("replace"), verdict.data.get("enter")
    what = "แทนที่ข้อความเดิมแล้วกด Enter" if replace and enter else "แทนที่ข้อความเดิม" if replace else "กด Enter"
    name = verdict.data["name"][:MAX_NAME]
    space = " " if enter else ""  # Thai needs none
    return f'{what}{space}ใน "{name}"' if name else f"{what} ใน {verdict.data['app']}"


def add_task_tools(server: MCPServer, one, run: Run) -> None:
    async def declined(task: str) -> str:
        now = await run("task_look", one.look, task)
        return (Result(False, "declined", now.data) if now.ok else now).to_json()

    async def ask(ctx: Context, task: str, question: str) -> bool:
        one.waiting(task)
        return await _yes(ctx, question)

    @server.tool()
    async def task_start(app: str) -> str:
        """Open an app and begin a task in it."""
        return (await run("task_start", one.start, app)).to_json()

    @server.tool()
    async def task_look(task: str) -> str:
        """The app as it is now: a numbered list and a picture."""
        return (await run("task_look", one.look, task)).to_json()

    @server.tool()
    async def task_press(task: str, seen: int, n: int, ctx: Context) -> str:
        """Press item n of the list numbered `seen`."""
        verdict = await run("check_press", one.check_press, task, seen, n)
        if verdict.code == "ask":
            if not await ask(ctx, task, _press_question(verdict)):
                return await declined(task)
        elif not verdict.ok:
            return verdict.to_json()
        return (await run("task_press", one.press, task, seen, n)).to_json()

    @server.tool()
    async def task_point(task: str, seen: int, x: float, y: float, name: str, ctx: Context) -> str:
        """Press at a place in the picture; `name` says what is there."""
        verdict = await run("check_point", one.check_point, task, seen, x, y, name)
        if verdict.code == "ask_points":
            question = f"{verdict.data['app']} ไม่บอกชื่อปุ่ม ให้ Nano กดตามภาพไหม แอปจะอยู่ข้างหน้าจนเสร็จ"
            if not await ask(ctx, task, question):
                return await declined(task)
            await run("allow_points", one.allow_points, task)
            verdict = await run("check_point", one.check_point, task, seen, x, y, name)
        if verdict.code == "ask":
            if not await ask(ctx, task, _press_question(verdict)):
                return await declined(task)
        elif not verdict.ok:
            return verdict.to_json()
        return (await run("task_point", one.point, task, seen, x, y, name)).to_json()

    @server.tool()
    async def task_write(task: str, seen: int, n: int | None, text: str, enter: bool, ctx: Context) -> str:
        """Write into field n, or where the last point was when n is null."""
        verdict = await run("check_write", one.check_write, task, seen, n, text, enter)
        if verdict.code == "ask":
            if not await ask(ctx, task, _write_question(verdict)):
                return await declined(task)
        elif not verdict.ok:
            return verdict.to_json()
        return (await run("task_write", one.write, task, seen, n, text, enter)).to_json()

    @server.tool()
    async def task_scroll(task: str, seen: int, down: bool) -> str:
        """Scroll one page."""
        return (await run("task_scroll", one.scroll, task, seen, down)).to_json()

    # These two touch no window, so they do not wait behind an action that is running.
    @server.tool()
    async def task_end(task: str, outcome: Literal["done", "failed", "stopped"]) -> str:
        """End the task."""
        return one.end(task, outcome).to_json()

    @server.tool()
    async def task_alive(task: str) -> str:
        """Whether the task still runs. Without this for 10 seconds, it ends."""
        return one.alive(task).to_json()
