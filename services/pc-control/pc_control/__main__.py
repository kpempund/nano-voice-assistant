"""Start with: pythonw -m pc_control"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Mapping
from logging.handlers import RotatingFileHandler
from pathlib import Path

import uvicorn
from dotenv import dotenv_values

from pc_control.actions import Actions
from pc_control.allowed import Allowed
from pc_control.apps import load_apps
from pc_control.desktop import Desktop
from pc_control.installed import Catalog, InstalledApps
from pc_control.keyboard import Keyboard
from pc_control.media import Media
from pc_control.overlay import Overlay
from pc_control.quiet import Quiet
from pc_control.screen import Screen
from pc_control.server import build_app
from pc_control.stop import EscWatcher, StopFlag
from pc_control.task import Task
from pc_control.volume import Volume

HERE = Path(__file__).resolve().parents[1]
REPO = HERE.parents[1]
PORT = 8091
MIN_TOKEN_CHARS = 32
SWEEP_S = 2


def read_token(env: Mapping[str, str | None]) -> str:
    token = (env.get("NANO_PC_TOKEN") or "").strip()
    if len(token) < MIN_TOKEN_CHARS:
        raise SystemExit(
            f"NANO_PC_TOKEN in .env must have at least {MIN_TOKEN_CHARS} characters. Make one with:\n"
            '  python -c "import secrets; print(secrets.token_urlsafe(32))"'
        )
    return token


def data_home(env: Mapping[str, str | None]) -> Path:
    """The folder with `.env` and `data/`: the desktop app may keep them outside this checkout."""
    return Path(env.get("NANO_DATA_HOME") or REPO)


def serve(app, port: int) -> None:
    # log_config=None: under pythonw there is no stdout and uvicorn's default config fails on it
    uvicorn.run(app, host="127.0.0.1", port=port, log_config=None)


def log_to_file() -> None:
    path = data_home(os.environ) / "data" / "pc-control.log"
    path.parent.mkdir(exist_ok=True)
    handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=1, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(message)s")


def sweep(task: Task) -> None:
    while True:
        time.sleep(SWEEP_S)
        task.sweep()


def main() -> None:
    log_to_file()
    try:
        data = data_home(os.environ)
        token = read_token({**dotenv_values(data / ".env"), **os.environ})
        known = load_apps(HERE / "apps.yaml")
        apps = Catalog(known, InstalledApps())
        stop, desktop, keyboard, cursor = StopFlag(), Desktop(), Keyboard(), Overlay()
        actions = Actions(
            apps=apps, allowed=Allowed(data / "data" / "pc-apps.json"), desktop=desktop, media=Media(), volume=Volume(),
            keyboard=keyboard, cursor=cursor, stop=stop,
        )
        task = Task(actions=actions, desktop=desktop, screen=Screen(), quiet=Quiet(desktop), keyboard=keyboard,
                    cursor=cursor)
        EscWatcher(stop, task.stop).start()
        threading.Thread(target=sweep, args=(task,), name="sweep", daemon=True).start()
        serve(build_app(actions, apps=known, token=token, port=PORT, task=task), PORT)
    except BaseException:
        logging.exception("pc-control stopped")  # pythonw shows nothing on screen
        raise


if __name__ == "__main__":
    main()
