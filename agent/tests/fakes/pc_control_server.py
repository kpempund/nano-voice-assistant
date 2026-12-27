"""Fake pc-control: the real tool names and JSON, no Windows."""

import json

from mcp.server.mcpserver import MCPServer

APPS = [
    {"id": "spotify", "name": "Spotify", "thai": ["สปอติฟาย"], "can_type": True},
    {"id": "chrome", "name": "Chrome", "thai": ["โครม"], "can_type": False},
]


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

        inner = mcp.streamable_http_app()

        async def app(scope, receive, send):
            if scope["type"] == "http" and dict(scope["headers"]).get(b"authorization") != f"Bearer {self.token}".encode():
                await send({"type": "http.response.start", "status": 401, "headers": []})
                await send({"type": "http.response.body", "body": b""})
                return
            await inner(scope, receive, send)

        return app
