"""Apps Nano opens must stay open when the desktop app ends its job."""

import subprocess

import pytest

from pc_control.apps import Start
from pc_control.desktop import Desktop


class Launched:
    def __init__(self, monkeypatch, *, exit_code=0, forbidden=False):
        self.calls = []

        def popen(args, **options):
            self.calls.append((args, options))
            if forbidden and options["creationflags"] & subprocess.CREATE_BREAKAWAY_FROM_JOB:
                raise PermissionError
            return type("Process", (), {"wait": lambda _, timeout: exit_code})()

        monkeypatch.setattr(subprocess, "Popen", popen)


def test_a_program_leaves_nanos_job_without_nanos_secrets(monkeypatch):
    launched = Launched(monkeypatch)
    monkeypatch.setenv("NANO_PC_TOKEN", "secret")
    Desktop().start(Start(exe="app.exe"))
    [(args, options)] = launched.calls
    assert args == ["app.exe"]
    assert options["creationflags"] & subprocess.CREATE_BREAKAWAY_FROM_JOB
    assert "NANO_PC_TOKEN" not in options["env"]


def test_an_opened_app_gets_none_of_what_nano_set_for_pc_control(monkeypatch):
    launched = Launched(monkeypatch)
    ours = ("NANO_DATA_HOME", "PYTHONUTF8", "PYTHONUNBUFFERED")
    for name in ours:
        monkeypatch.setenv(name, "1")
    Desktop().start(Start(exe="app.exe"))
    assert not set(ours) & set(launched.calls[0][1]["env"])


def test_it_still_starts_in_a_job_that_nothing_may_leave(monkeypatch):
    launched = Launched(monkeypatch, forbidden=True)
    Desktop().start(Start(exe="app.exe"))
    assert not launched.calls[-1][1]["creationflags"] & subprocess.CREATE_BREAKAWAY_FROM_JOB


def test_a_start_menu_app_is_opened_from_outside_the_job(monkeypatch):
    launched = Launched(monkeypatch)
    Desktop().start(Start(shell="Some.App"))
    [(args, options)] = launched.calls
    assert args[-1] == "shell:AppsFolder\\Some.App"
    assert options["creationflags"] & subprocess.CREATE_BREAKAWAY_FROM_JOB


def test_a_start_menu_app_that_will_not_open_is_reported(monkeypatch):
    Launched(monkeypatch, exit_code=1)
    with pytest.raises(FileNotFoundError):
        Desktop().start(Start(shell="Some.App"))
