"""The connection to services/pc-control, the Windows program that operates this PC."""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from urllib.parse import urlsplit

from livekit.agents.llm import ToolError

from nano.mcp.client import McpClient, McpUnavailable
from nano.mcp.config import McpServerConfig
from nano.mcp.eliciting import ElicitationHandler, ElicitDecision, ElicitRequest
from nano.ui_events import UiEvents

log = logging.getLogger(__name__)

PROBE_S = 1.0
TASK_WAIT_S = 150.0  # a question may wait a minute for another one to end, then a minute for you
TASK_ACTIONS = ("task_start", "task_look", "task_press", "task_point", "task_write", "task_scroll")
TASK_CONTROL = ("task_alive", "task_end")  # must get through while an action waits
ACTIONS = ("open_app", "media", "volume", "type_text", "allow_app")


@dataclass(frozen=True)
class PcApp:
    """An app with Thai spellings. Every other installed app can be used too, by its name."""

    id: str
    name: str
    thai: tuple[str, ...]


class PcLink:
    def __init__(self, url: str, token: str, events: UiEvents) -> None:
        self.apps: list[PcApp] = []
        self._events = events
        self._url = url
        self._online: bool | None = None
        self.on_ask: ElicitationHandler | None = None  # answers a task's questions

        def config(reads: tuple[str, ...], actions: tuple[str, ...]) -> McpServerConfig:
            return McpServerConfig(
                name="pc", url=url, tools=dict.fromkeys((*reads, *actions), "pc"),
                write_tools=frozenset(actions),  # never sent twice
                result_max_chars={"pc": 600}, ui_cards={}, headers={"Authorization": f"Bearer {token}"})

        self._client = McpClient(config(("list_apps", "find_app", *TASK_CONTROL), ACTIONS))
        self._tasks = McpClient(config((), TASK_ACTIONS), timeout_s=TASK_WAIT_S, on_elicit=self._ask)

    async def refresh(self) -> bool:
        """Read the app list. Also notices when the program starts, stops or restarts."""
        try:
            found = json.loads(await self._client.call("list_apps", {}))["apps"]
        except (McpUnavailable, ToolError, ValueError, KeyError) as exc:
            log.debug("pc-control unavailable: %s", exc)
            await self._set_online(False)
            return False
        self.apps = [PcApp(a["id"], a["name"], tuple(a["thai"])) for a in found]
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
        await self._check()
        return json.loads(await self._client.call(tool, args))

    async def task_call(self, tool: str, args: dict) -> dict:
        """One step of a task. Raises like `call`."""
        if tool in TASK_CONTROL:
            return json.loads(await self._client.call(tool, args))
        await self._check()
        return json.loads(await self._tasks.call(tool, args))

    async def _ask(self, request: ElicitRequest) -> ElicitDecision:
        return await self.on_ask(request) if self.on_ask else ElicitDecision("decline")

    async def _check(self) -> None:
        """Before an action, find out that the program was closed or restarted: a failed action is always
        uncertain, a failed look is not. Takes a few milliseconds when all is well."""
        address = urlsplit(self._url)
        try:
            _, writer = await asyncio.wait_for(asyncio.open_connection(address.hostname, address.port), PROBE_S)
        except (OSError, TimeoutError) as exc:
            raise McpUnavailable("pc-control is not running") from exc
        writer.close()
        await self._client.call("list_apps", {})  # reconnects if the program is a new one

    async def aclose(self) -> None:
        await self._tasks.aclose()
        await self._client.aclose()
