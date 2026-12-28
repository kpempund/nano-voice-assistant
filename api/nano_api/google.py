"""Google workspace-mcp connection status, consent URL extraction, and disconnect."""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from nano_api.mcp_probe import ProbeError, call_tool_text

AUTH_MARKER = "ACTION REQUIRED: Google Authentication"
PROBE_TOOL = "list_calendars"
CACHE_TTL_S = 30.0
ERROR_TTL_S = 3.0  # an unreachable server is usually one that is still starting
PROBE_TIMEOUT_S = 10.0  # its first call after a start takes several seconds

_CONSENT_URL_RE = re.compile(r"https://accounts\.google\.com/\S+")


@dataclass
class GoogleStatus:
    connected: bool
    email: str | None
    consent_url: str | None
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _extract_consent_url(text: str) -> str | None:
    match = _CONSENT_URL_RE.search(text)
    if not match:
        return None
    return match.group(0).rstrip(").,;'\"*")


class GoogleConnection:
    """Manages cached Google auth status and local credential deletion."""

    def __init__(
        self,
        *,
        mcp_url: str,
        creds_dir: Path,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._mcp_url = mcp_url
        self._creds_dir = Path(creds_dir)
        self._clock = clock
        self._cached_status: GoogleStatus | None = None
        self._cached_at: float | None = None
        self._ttl = CACHE_TTL_S
        self._probe: asyncio.Task[GoogleStatus] | None = None

    def _credential_files(self) -> list[Path]:
        """Per-user credential files only (`<email>.json`); excludes e.g. oauth_states.json."""
        if not self._creds_dir.exists():
            return []
        return [
            p
            for p in self._creds_dir.glob("*.json")
            if p.is_file() and "@" in p.stem
        ]

    def current_email(self) -> str | None:
        files = self._credential_files()
        if not files:
            return None
        newest = max(files, key=lambda p: p.stat().st_mtime)
        return newest.stem

    async def status(
        self, *, refresh: bool = False, timeout_s: float = PROBE_TIMEOUT_S
    ) -> GoogleStatus:
        """After `timeout_s` it answers with what it knew last, and the question to Google goes on:
        giving up on it would make every slow first call fail again."""
        now = self._clock()
        if (
            not refresh
            and self._cached_status is not None
            and self._cached_at is not None
            and (now - self._cached_at) < self._ttl
        ):
            return self._cached_status

        if self._probe is None or self._probe.done():
            self._probe = asyncio.create_task(self._ask())
        probe = self._probe
        await asyncio.wait({probe}, timeout=timeout_s)
        if probe.done() and not probe.cancelled():
            return probe.result()
        return self._cached_status or GoogleStatus(
            connected=False, email=self.current_email(), consent_url=None, detail="warming"
        )

    async def _ask(self) -> GoogleStatus:
        email = self.current_email()
        ttl = CACHE_TTL_S
        try:
            text, is_error = await call_tool_text(
                self._mcp_url,
                PROBE_TOOL,
                {"user_google_email": email or ""},
                timeout_s=PROBE_TIMEOUT_S,
            )
        except ProbeError as exc:
            ttl = ERROR_TTL_S
            status = GoogleStatus(
                connected=False,
                email=email,
                consent_url=None,
                detail=f"workspace-mcp unreachable: {exc}",
            )
        else:
            if email is None:
                status = GoogleStatus(
                    connected=False,
                    email=None,
                    consent_url=_extract_consent_url(text),
                    detail="not signed in",
                )
            elif AUTH_MARKER in text:
                status = GoogleStatus(
                    connected=False,
                    email=email,
                    consent_url=_extract_consent_url(text),
                    detail="authorization required",
                )
            elif is_error:
                status = GoogleStatus(
                    connected=False,
                    email=email,
                    consent_url=_extract_consent_url(text),
                    detail=text.strip() or "tool error",
                )
            else:
                status = GoogleStatus(
                    connected=True,
                    email=email,
                    consent_url=None,
                    detail="ok",
                )

        if self._probe is asyncio.current_task():  # not disconnected meanwhile
            self._cached_status = status
            self._cached_at = self._clock()
            self._ttl = ttl
        return status

    def disconnect(self) -> GoogleStatus:
        for path in self._credential_files():
            path.unlink(missing_ok=True)
        self._probe = None  # an answer still on its way is about the old login
        self._cached_status = None
        self._cached_at = None
        return GoogleStatus(
            connected=False,
            email=None,
            consent_url=None,
            detail="not signed in",
        )
