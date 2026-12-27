"""Fake pc-control: the real tool names and JSON, no Windows."""

import json

from mcp.server.mcpserver import Context, MCPServer
from pydantic import BaseModel

APPS = [
    {"id": "spotify", "name": "Spotify", "thai": ["สปอติฟาย"]},
    {"id": "chrome", "name": "Chrome", "thai": ["โครม"]},
]


class Approve(BaseModel):
    ok: bool


class FakePc:
    def __init__(self, token: str):
        self.token = token
        self.calls: list[tuple[str, dict]] = []
        self.on_call = None  # runs after a call is recorded, before the answer

    def build_app(self):
        mcp = MCPServer("fake-pc")

        async def record(name, **args):
            self.calls.append((name, args))
            if self.on_call:
                await self.on_call()
            return json.dumps({"ok": True, "code": "ok"})

        @mcp.tool()
        def list_apps() -> str:
            return json.dumps({"ok": True, "code": "ok", "apps": APPS}, ensure_ascii=False)

        @mcp.tool()
        async def media(command: str) -> str:
            return await record("media", command=command)

        @mcp.tool()
        async def task_start(app: str) -> str:
            return await record("task_start", app=app)

        @mcp.tool()
        async def task_press(task: str, seen: int, n: int, ctx: Context) -> str:
            answer = await ctx.elicit(f'กด "{n}"', Approve)
            if answer.action != "accept" or not answer.data.ok:
                return json.dumps({"ok": False, "code": "declined"})
            return await record("task_press", n=n)

        @mcp.tool()
        async def task_alive(task: str) -> str:
            return await record("task_alive", task=task)

        inner = mcp.streamable_http_app()

        async def app(scope, receive, send):
            if scope["type"] == "http" and dict(scope["headers"]).get(b"authorization") != f"Bearer {self.token}".encode():
                await send({"type": "http.response.start", "status": 401, "headers": []})
                await send({"type": "http.response.body", "body": b""})
                return
            await inner(scope, receive, send)

        return app
