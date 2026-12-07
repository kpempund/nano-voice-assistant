"""Thin client over LiveKit's MCPServerHTTP for the local workspace-mcp server."""

from __future__ import annotations

import logging

from livekit.agents.llm import ToolError
from livekit.agents.llm.mcp import MCPToolResultContext, MCPServerHTTP
from livekit.agents.llm.tool_context import get_raw_function_info

from nano.mcp.config import McpServerConfig

log = logging.getLogger(__name__)


class McpUnavailable(Exception):
    """The MCP server could not be reached (connect or transport failure)."""


def _join_text(ctx: MCPToolResultContext) -> str:
    return "\n".join(part.text for part in ctx.result.content if hasattr(part, "text"))


class McpClient:
    def __init__(self, cfg: McpServerConfig, *, timeout_s: float = 20.0) -> None:
        self._cfg = cfg
        self._timeout_s = timeout_s
        self._server: MCPServerHTTP | None = None
        self._tools: dict[str, object] = {}
        self.healthy = False
        self.last_error: str | None = None

    def _new_server(self) -> MCPServerHTTP:
        return MCPServerHTTP(
            url=self._cfg.url,
            transport_type="streamable_http",
            client_session_timeout_seconds=self._timeout_s,
            timeout=min(self._timeout_s, 5.0),
            tool_result_resolver=_join_text,
        )

    async def connect(self) -> None:
        await self._close_server()
        server = self._new_server()
        try:
            await server.initialize()
            tools = await server.list_tools()
        except BaseException as exc:
            self._fail(exc)
            try:
                await server.aclose()
            except BaseException:
                log.debug("closing failed MCP server raised", exc_info=True)
            if not isinstance(exc, Exception):
                raise
            raise McpUnavailable(self.last_error) from exc
        self._server = server
        self._tools = {get_raw_function_info(t).name: t for t in tools}
        self.healthy = True
        self.last_error = None

    def _fail(self, exc: BaseException) -> None:
        self.healthy = False
        self.last_error = f"{type(exc).__name__}: {exc}"[:300]

    def available_tools(self) -> list[str]:
        return [name for name in self._cfg.tools if name in self._tools]

    def describe(self, name: str) -> tuple[str, dict]:
        info = get_raw_function_info(self._tools[name])
        schema = info.raw_schema
        return schema.get("description") or "", schema.get("parameters") or {}

    async def call(self, name: str, args: dict) -> str:
        if name not in self._tools:
            raise McpUnavailable(f"tool {name!r} is not available")
        if self._server is None or not self._server.initialized:
            await self.connect()
        try:
            return await self._invoke(name, args)
        except ToolError:
            raise
        except Exception as exc:
            self._fail(exc)
            log.warning("MCP call %s failed (%s); reconnecting", name, self.last_error)
        await self.connect()  # raises McpUnavailable if still down
        if name in self._cfg.write_tools:
            # The first attempt may have reached the server; never replay a write.
            raise McpUnavailable(f"connection lost during {name}; not retried")
        try:
            return await self._invoke(name, args)
        except ToolError:
            raise
        except Exception as exc:
            self._fail(exc)
            raise McpUnavailable(self.last_error) from exc

    async def _invoke(self, name: str, args: dict) -> str:
        result = await self._tools[name](raw_arguments=args)
        return result if isinstance(result, str) else str(result)

    async def _close_server(self) -> None:
        server, self._server, self._tools = self._server, None, {}
        if server is not None:
            try:
                await server.aclose()
            except Exception:
                log.debug("closing MCP server raised", exc_info=True)

    async def aclose(self) -> None:
        await self._close_server()
        self.healthy = False
