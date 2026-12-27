"""Start with: pythonw -m pc_control"""

from __future__ import annotations

from collections.abc import Mapping

MIN_TOKEN_CHARS = 32


def read_token(env: Mapping[str, str | None]) -> str:
    token = (env.get("NANO_PC_TOKEN") or "").strip()
    if len(token) < MIN_TOKEN_CHARS:
        raise SystemExit(
            f"NANO_PC_TOKEN in .env must have at least {MIN_TOKEN_CHARS} characters. Make one with:\n"
            '  python -c "import secrets; print(secrets.token_urlsafe(32))"'
        )
    return token
