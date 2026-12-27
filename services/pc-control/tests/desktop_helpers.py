"""Starts tests/testapp.ps1 and closes it again."""

import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

from pc_control.apps import App, Start
from pc_control.desktop import Desktop

PROCESS = "powershell.exe"
TESTAPP = App("testapp", "Test app", start=Start(exe=PROCESS), process=PROCESS)
TITLE = "Nano test app"


def wait_for(check, seconds=20):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if found := check():
            return found
        time.sleep(0.05)
    raise AssertionError("timed out")


@contextmanager
def open_testapp(focus="text", out=None):
    args = [PROCESS, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(Path(__file__).with_name("testapp.ps1")),
            "-Focus", focus]
    if out:
        args += ["-Out", str(out)]
    desktop = Desktop()
    before = {w.hwnd for w in desktop.windows(PROCESS)}
    proc = subprocess.Popen(args, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        yield wait_for(lambda: next((w for w in desktop.windows(PROCESS) if w.hwnd not in before), None))
    finally:
        proc.kill()
        proc.wait()
