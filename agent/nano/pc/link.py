"""The connection to services/pc-control, the Windows program that operates this PC."""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass

from livekit.agents.llm import ToolError

from nano.mcp.client import McpClient, McpUnavailable
from nano.mcp.config import McpServerConfig
from nano.ui_events import UiEvents

log = logging.getLogger(__name__)

ACTIONS = ("open_app", "media", "volume", "type_text")


@dataclass(frozen=True)
class PcApp:
    id: str
    name: str
    thai: tuple[str, ...]
    can_type: bool


class PcLink:
    def __init__(self, url: str, token: str, events: UiEvents) -> None:
        self.apps: list[PcApp] = []
        self._events = events
        self._online: bool | None = None
        self._client = McpClient(McpServerConfig(
            name="pc", url=url,
            tools=dict.fromkeys(("list_apps", *ACTIONS), "pc"),
            write_tools=frozenset(ACTIONS),  # never sent twice
            result_max_chars={"pc": 600}, ui_cards={},
            headers={"Authorization": f"Bearer {token}"},
        ))

    async def refresh(self) -> bool:
        """Read the app list. Also notices when the program starts, stops or restarts."""
        try:
            found = json.loads(await self._client.call("list_apps", {}))["apps"]
        except (McpUnavailable, ToolError, ValueError, KeyError) as exc:
            log.debug("pc-control unavailable: %s", exc)
            await self._set_online(False)
            return False
        self.apps = [PcApp(a["id"], a["name"], tuple(a["thai"]), a["can_type"]) for a in found]
        await self._set_online(True)
        return True

    async def _set_online(self, online: bool) -> None:
        if online != self._online:
            self._online = online
            log.info("pc-control is %s", "online" if online else "offline")
            await self._events.health("pc", online, "" if online else "offline")

    async def watch(self, interval_s: float = 15.0) -> None:
        while True:
            await asyncio.sleep(interval_s)
            await self.refresh()

    async def call(self, tool: str, args: dict) -> dict:
        """Raises McpUnavailable (nothing happened) or McpUncertain (it may have)."""
        return json.loads(await self._client.call(tool, args))

    async def aclose(self) -> None:
        await self._client.aclose()
