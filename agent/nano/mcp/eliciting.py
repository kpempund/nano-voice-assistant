"""MCP HTTP client that answers server-initiated elicitation through a handler.

livekit-agents 1.9.1 creates its ``mcp.ClientSession`` without an
``elicitation_callback``, so every elicitation is rejected. ``ElicitingMCPServerHTTP``
overrides ``_run_client`` to install one (design §6.2, §7).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal

import mcp.types
from livekit.agents.llm.mcp import MCPServerHTTP
from mcp import ClientSession
from mcp.client.session import ClientRequestContext

logger = logging.getLogger("nano.mcp.eliciting")


@dataclass(frozen=True)
class ElicitRequest:
    server_id: str
    message: str
    requested_schema: dict | None


@dataclass(frozen=True)
class ElicitDecision:
    action: Literal["accept", "decline", "cancel"]
    content: dict | None = None


ElicitationHandler = Callable[[ElicitRequest], Awaitable[ElicitDecision]]


class ElicitingMCPServerHTTP(MCPServerHTTP):
    def __init__(
        self,
        url: str,
        *,
        server_id: str,
        on_elicit: ElicitationHandler,
        elicit_timeout: float = 60.0,
        **kwargs: Any,
    ) -> None:
        super().__init__(url, **kwargs)
        self.server_id = server_id
        self._on_elicit = on_elicit
        self._elicit_timeout = elicit_timeout

    async def _on_elicitation(
        self, context: ClientRequestContext, params: mcp.types.ElicitRequestParams
    ) -> mcp.types.ElicitResult | mcp.types.ErrorData:
        # URL-mode params carry no schema; form-mode params carry `requested_schema`.
        request = ElicitRequest(
            server_id=self.server_id,
            message=params.message,
            requested_schema=getattr(params, "requested_schema", None),
        )
        try:
            decision = await asyncio.wait_for(self._on_elicit(request), self._elicit_timeout)
        except asyncio.TimeoutError:
            logger.warning("elicitation from %s timed out; cancelling", self.server_id)
            return mcp.types.ElicitResult(action="cancel")
        except Exception:
            logger.exception("elicitation handler for %s failed; cancelling", self.server_id)
            return mcp.types.ElicitResult(action="cancel")
        return mcp.types.ElicitResult(action=decision.action, content=decision.content)

    # Copied from livekit-agents 1.9.1 `MCPServer._run_client`; the only change is
    # `elicitation_callback=self._on_elicitation` on `ClientSession`.
    async def _run_client(self, ready_fut: asyncio.Future[None]) -> None:
        try:
            async with self.client_streams() as streams:
                receive_stream, send_stream = streams[0], streams[1]
                async with ClientSession(
                    receive_stream,
                    send_stream,
                    read_timeout_seconds=self._read_timeout or None,
                    elicitation_callback=self._on_elicitation,
                ) as client:
                    await client.initialize()
                    self._client = client
                    if not ready_fut.done():
                        ready_fut.set_result(None)

                    await self._closing_ev.wait()
        except BaseException as e:
            if not ready_fut.done():
                if isinstance(e, asyncio.CancelledError):
                    ready_fut.cancel()  # nobody is waiting for it any more
                else:
                    ready_fut.set_exception(e)  # raising from `await initialize()`
            else:
                if isinstance(e, Exception):
                    logger.exception("MCP client connection failed with unexpected error")
                raise
        finally:
            self._client = None
            self._raw_tools = None
            self._closing_ev.clear()
