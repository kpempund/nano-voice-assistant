"""Load and validate the MCP server declarations (config/mcp_servers.yaml)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from nano.config import ConfigError

MAX_FLAT_TOOLS = 12
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "mcp_servers.yaml"

_ENV_RE = re.compile(r"\$\{(\w+)(?::-([^}]*))?\}")


@dataclass(frozen=True)
class McpServerConfig:
    name: str
    url: str
    tools: dict[str, str]  # tool name -> domain
    write_tools: frozenset[str]
    result_max_chars: dict[str, int]  # domain -> limit
    ui_cards: dict[str, str]  # tool name -> card kind
    headers: dict[str, str] = field(default_factory=dict, repr=False)  # may hold a token

    def max_chars(self, tool: str) -> int:
        return self.result_max_chars[self.tools[tool]]


def _substitute(text: str, env: Mapping[str, str]) -> str:
    def repl(m: re.Match[str]) -> str:
        value = env.get(m.group(1))
        if value:
            return value
        if m.group(2) is not None:
            return m.group(2)
        raise ConfigError(f"MCP config references unset variable {m.group(1)}")

    return _ENV_RE.sub(repl, text)


def _parse_server(name: str, raw: Mapping, env: Mapping[str, str]) -> McpServerConfig:
    try:
        url = _substitute(str(raw["url"]), env)
        allowed = raw["allowed_tools"]
    except KeyError as e:
        raise ConfigError(f"MCP server {name!r} is missing {e.args[0]!r}") from e

    tools: dict[str, str] = {}
    for domain, names in allowed.items():
        for tool in names:
            tools[tool] = domain

    write_tools = frozenset(raw.get("write_tools") or [])
    for tool in sorted(write_tools - tools.keys()):
        raise ConfigError(f"MCP server {name!r}: write tool {tool!r} is not in allowed_tools")

    ui_cards = dict(raw.get("ui_cards") or {})
    for tool in sorted(ui_cards.keys() - tools.keys()):
        raise ConfigError(f"MCP server {name!r}: ui_cards tool {tool!r} is not in allowed_tools")

    limits = {d: int(n) for d, n in (raw.get("result_max_chars") or {}).items()}
    for domain in sorted(set(tools.values()) - limits.keys()):
        raise ConfigError(f"MCP server {name!r}: no result_max_chars for domain {domain!r}")

    return McpServerConfig(name, url, tools, write_tools, limits, ui_cards)


def load_mcp_config(path: Path, *, env: Mapping[str, str]) -> list[McpServerConfig]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    servers_raw = (data or {}).get("servers")
    if not isinstance(servers_raw, Mapping) or not servers_raw:
        raise ConfigError(f"{path}: expected a non-empty 'servers' mapping")
    servers = [_parse_server(name, raw, env) for name, raw in servers_raw.items()]
    total = sum(len(s.tools) for s in servers)
    if total > MAX_FLAT_TOOLS:
        raise ConfigError(
            f"{total} MCP tools configured; the flat agent allows at most {MAX_FLAT_TOOLS}"
        )
    return servers
