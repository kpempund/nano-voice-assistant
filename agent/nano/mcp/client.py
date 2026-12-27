"""Thin client over LiveKit's MCPServerHTTP for the local workspace-mcp server."""

from __future__ import annotations

import asyncio
import logging

from livekit.agents.llm import ToolError
from livekit.agents.llm.mcp import MCPToolResultContext, MCPServerHTTP
from livekit.agents.llm.tool_context import get_raw_function_info

from nano.mcp.config import McpServerConfig
from nano.mcp.eliciting import ElicitationHandler, ElicitingMCPServerHTTP

log = logging.getLogger(__name__)


class McpUnavailable(Exception):
    """The MCP server could not be reached (connect or transport failure)."""


class McpUncertain(McpUnavailable):
    """The connection broke during a write: it may or may not have happened."""


def _join_text(ctx: MCPToolResultContext) -> str:
    return "\n".join(part.text for part in ctx.result.content if hasattr(part, "text"))


class McpClient:
    def __init__(self, cfg: McpServerConfig, *, timeout_s: float = 20.0,
                 on_elicit: ElicitationHandler | None = None) -> None:
        self._cfg = cfg
        self._on_elicit = on_elicit  # answers questions the server asks during a call
        self._timeout_s = timeout_s
        self._server: MCPServerHTTP | None = None
        self._tools: dict[str, object] = {}
        self._known: list[str] = []  # tool names from the last successful list
        self._lock = asyncio.Lock()  # serialises connect/reconnect
        self._generation = 0  # bumped on every successful connect
        self.healthy = False
        self.last_error: str | None = None

    def _new_server(self) -> MCPServerHTTP:
        options = dict(
            headers=self._cfg.headers or None,
            transport_type="streamable_http",
            client_session_timeout_seconds=self._timeout_s,
            timeout=min(self._timeout_s, 5.0),
            tool_result_resolver=_join_text,
        )
        if self._on_elicit is None:
            return MCPServerHTTP(url=self._cfg.url, **options)
        return ElicitingMCPServerHTTP(
            self._cfg.url, server_id=self._cfg.name, on_elicit=self._on_elicit, elicit_timeout=self._timeout_s, **options)

    async def connect(self) -> None:
        async with self._lock:
            await self._connect_locked()

    async def _reconnect(self, seen_generation: int) -> None:
        """Reconnect unless another caller already did since `seen_generation` was read."""
        async with self._lock:
            if self._generation != seen_generation and self._server is not None:
                return
            await self._connect_locked()

    async def _connect_locked(self) -> None:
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
        self._known = list(self._tools)
        self._generation += 1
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
        if name not in (self._known or self._cfg.tools):
            raise McpUnavailable(f"tool {name!r} is not available")
        generation = self._generation
        if self._server is None or not self._server.initialized or name not in self._tools:
            await self._reconnect(generation)  # raises McpUnavailable if still down
            generation = self._generation
        try:
            return await self._invoke(name, args)
        except ToolError:
            raise
        except Exception as exc:
            self._fail(exc)
            log.warning("MCP call %s failed (%s); reconnecting", name, self.last_error)
        if name in self._cfg.write_tools:
            # The first attempt may have reached the server; never replay a write.
            try:
                await self._reconnect(generation)  # for the next call
            except McpUnavailable:
                pass
            raise McpUncertain(f"connection lost during {name}; not retried")
        await self._reconnect(generation)  # raises McpUnavailable if still down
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
