"""MCP server config loader and tool availability status."""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from nano_api.mcp_probe import ProbeError, list_tool_names

_ENV_RE = re.compile(r"\$\{(\w+)(?::-([^}]*))?\}")


def _substitute(text: str, env: Mapping[str, str]) -> str:
    def repl(match: re.Match[str]) -> str:
        val = env.get(match.group(1))
        if val:
            return val
        if match.group(2) is not None:
            return match.group(2)
        raise ValueError(f"MCP config references unset variable {match.group(1)}")

    return _ENV_RE.sub(repl, text)


def load_servers(path: Path, env: Mapping[str, str]) -> list[dict[str, Any]]:
    """Parse mcp_servers.yaml into a list of {name, url, allowed} dicts."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    servers_raw = data.get("servers") or {}
    servers: list[dict[str, Any]] = []
    for name, raw in servers_raw.items():
        url = _substitute(str(raw["url"]), env)
        allowed: list[str] = []
        for names in (raw.get("allowed_tools") or {}).values():
            allowed.extend(names)
        servers.append({"name": name, "url": url, "allowed": allowed})
    return servers


async def server_status(server: dict[str, Any]) -> dict[str, Any]:
    """Probe a single MCP server and report allowed/available/missing tool counts."""
    allowed = list(server["allowed"])
    try:
        listed = await list_tool_names(server["url"], timeout_s=2.0)
    except ProbeError as exc:
        return {
            "name": server["name"],
            "url": server["url"],
            "ok": False,
            "tools_allowed": len(allowed),
            "tools_available": 0,
            "missing": sorted(allowed),
            "last_error": str(exc),
        }

    listed_set = set(listed)
    allowed_set = set(allowed)
    missing = sorted(allowed_set - listed_set)
    available = len(allowed_set & listed_set)
    return {
        "name": server["name"],
        "url": server["url"],
        "ok": len(missing) == 0,
        "tools_allowed": len(allowed),
        "tools_available": available,
        "missing": missing,
        "last_error": None,
    }
