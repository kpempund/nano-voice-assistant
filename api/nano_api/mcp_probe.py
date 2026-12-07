"""Lightweight MCP client probes with strict timeouts."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

T = TypeVar("T")


class ProbeError(Exception):
    """Raised when an MCP probe fails or times out."""


def _unwrap_error(exc: BaseException) -> str:
    if isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        return _unwrap_error(exc.exceptions[0])
    msg = str(exc).strip()
    return msg or type(exc).__name__


async def _run_probe(
    url: str,
    timeout_s: float,
    fn: Callable[[ClientSession], Awaitable[T]],
) -> T:
    try:
        async with asyncio.timeout(timeout_s):
            async with streamable_http_client(url) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    return await fn(session)
    except Exception as exc:
        raise ProbeError(_unwrap_error(exc)) from exc


async def list_tool_names(url: str, *, timeout_s: float = 2.0) -> list[str]:
    """Return the tool names advertised by an MCP server."""
    async def _list(session: ClientSession) -> list[str]:
        result = await session.list_tools()
        return [tool.name for tool in result.tools]

    return await _run_probe(url, timeout_s, _list)


async def call_tool_text(
    url: str,
    name: str,
    args: dict,
    *,
    timeout_s: float = 2.0,
) -> tuple[str, bool]:
    """Call an MCP tool and return (joined_text, is_error)."""
    async def _call(session: ClientSession) -> tuple[str, bool]:
        result = await session.call_tool(name, args)
        texts = [
            block.text
            for block in result.content
            if getattr(block, "text", None) is not None
        ]
        return "\n".join(texts), bool(result.is_error)

    return await _run_probe(url, timeout_s, _call)
