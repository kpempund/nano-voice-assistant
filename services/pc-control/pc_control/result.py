"""What every action returns."""

from __future__ import annotations

import json
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Result:
    ok: bool
    code: str = "ok"
    data: dict = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps({"ok": self.ok, "code": self.code, **self.data}, ensure_ascii=False)


def refused(code: str, **data) -> Result:
    return Result(False, code, data)
