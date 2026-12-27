"""The MCP server Nano's agent talks to. Local only, behind a token, closed to web pages."""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol

import comtypes
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from pc_control.apps import App
from pc_control.result import Result, refused
from pc_control.server_task import add_task_tools

WAIT_S = 0.2

log = logging.getLogger("pc_control")
for _name in ("mcp", "sse_starlette"):
    logging.getLogger(_name).setLevel(logging.WARNING)  # their debug lines include the text to type and the lists


class ActionSet(Protocol):
    def find_app(self, app: str, use: str) -> Result: ...
    def allow_app(self, app_id: str, use: str) -> Result: ...
    def open_app(self, app: str) -> Result: ...
    def media(self, command: str) -> Result: ...
    def volume(self, command: str, level: int | None = None) -> Result: ...
    def type_text(self, app: str, text: str) -> Result: ...
    def cancel(self) -> None: ...


class Guard:
    """Lets through only requests that carry the token and do not come from a web page."""

    def __init__(self, app, token: str) -> None:
        self._app = app
        self._expected = f"Bearer {token}".encode()

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            if not hmac.compare_digest(headers.get(b"authorization", b""), self._expected):
                return await self._refuse(send, 401)
            if b"origin" in headers:  # only browsers send it
                return await self._refuse(send, 403)
        await self._app(scope, receive, send)

    @staticmethod
    async def _refuse(send, status: int) -> None:
        await send({"type": "http.response.start", "status": status, "headers": [(b"content-length", b"0")]})
        await send({"type": "http.response.body", "body": b""})


def build_app(actions: ActionSet, *, apps: dict[str, App], token: str, port: int, task=None):
    def one_thread(name: str) -> ThreadPoolExecutor:
        return ThreadPoolExecutor(max_workers=1, thread_name_prefix=name, initializer=comtypes.CoInitializeEx,
                                  initargs=(comtypes.COINIT_MULTITHREADED,))

    # One action at a time in each. Sound has its own: "pause" must not wait for a slow app to open.
    windows, sound = one_thread("windows"), one_thread("sound")
    server = MCPServer("pc-control")

    async def perform(worker: ThreadPoolExecutor, name: str, cancel: Callable[[], None] | None,
                      action: Callable[..., Result | None], *args) -> Result:
        started = time.perf_counter()
        try:
            loop = asyncio.get_running_loop()
            while (result := await loop.run_in_executor(worker, action, *args) or Result(True)).data.get("wait"):
                await asyncio.sleep(WAIT_S)  # here, so that other actions can run in between
        except asyncio.CancelledError:
            if cancel:
                cancel()
            raise
        except Exception:
            log.exception("%s failed", name)
            result = refused("failed")
        log.info("%s -> %s in %d ms", name, result.code, (time.perf_counter() - started) * 1000)
        return result

    async def run(worker: ThreadPoolExecutor, name: str, action: Callable[..., Result], *args) -> str:
        cancel = actions.cancel if worker is windows else None
        return (await perform(worker, name, cancel, action, *args)).to_json()

    if task is not None:
        def stop_task() -> None:
            task.stop.set()
            actions.cancel()  # it may be opening its app

        async def run_in_task(name: str, action: Callable[..., Result | None], *args) -> Result:
            return await perform(windows, name, stop_task, action, *args)

        add_task_tools(server, task, run_in_task)

    @server.tool()
    def list_apps() -> str:
        """Apps with Thai spellings. Every other installed app can be used by its name."""
        return json.dumps({"ok": True, "code": "ok", "apps": [
            {"id": a.id, "name": a.name, "thai": list(a.thai)} for a in apps.values()
        ]}, ensure_ascii=False)

    @server.tool()
    async def find_app(app: str, use: str) -> str:
        """Which app that is, and whether it may be used to "open" (and type) or for a "task"."""
        return await run(windows, "find_app", actions.find_app, app, use)

    @server.tool()
    async def allow_app(id: str, use: str) -> str:
        """Remember that the user allowed this app."""
        return await run(windows, "allow_app", actions.allow_app, id, use)

    @server.tool()
    async def open_app(app: str) -> str:
        """Start an app or bring it to the front."""
        return await run(windows, "open_app", actions.open_app, app)

    @server.tool()
    async def media(command: str) -> str:
        """play, pause, next or previous."""
        return await run(sound, f"media {command}", actions.media, command)

    @server.tool()
    async def volume(command: str, level: int | None = None) -> str:
        """up, down, mute, unmute, or set with a level from 0 to 100."""
        return await run(sound, f"volume {command}", actions.volume, command, level)

    @server.tool()
    async def type_text(app: str, text: str) -> str:
        """Type text where the app's text cursor is."""
        return await run(windows, "type_text", actions.type_text, app, text)

    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[f"{host}:{port}" for host in ("127.0.0.1", "localhost", "host.docker.internal")],
        allowed_origins=[],
    )
    return Guard(server.streamable_http_app(transport_security=security), token)
