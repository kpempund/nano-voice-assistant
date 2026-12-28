"""Windows on the screen: find them, start their apps, bring them to the front."""

from __future__ import annotations

import ctypes
import os
import shlex
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from ctypes import POINTER, c_int, c_void_p, c_wchar_p, wintypes
from dataclasses import dataclass
from pathlib import Path

import comtypes
import uiautomation as uia
from comtypes import COMMETHOD, GUID, HRESULT
from pycaw.api.mmdeviceapi import PROPERTYKEY, IPropertyStore

from pc_control.apps import App, Start
from pc_control.installed import owns

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
shell32 = ctypes.OleDLL("shell32")
dwmapi = ctypes.WinDLL("dwmapi")

user32.SetProcessDpiAwarenessContext.argtypes = [c_void_p]
user32.SetProcessDpiAwarenessContext(c_void_p(-4))  # real pixels on every monitor

_EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [_EnumProc, wintypes.LPARAM]
user32.GetForegroundWindow.restype = wintypes.HWND
for _name in ("SetForegroundWindow", "BringWindowToTop", "IsWindowVisible", "IsIconic"):
    getattr(user32, _name).argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, c_int]
user32.GetWindowRect.argtypes = [wintypes.HWND, POINTER(wintypes.RECT)]
user32.GetWindowLongW.argtypes = [wintypes.HWND, c_int]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, c_void_p, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, POINTER(wintypes.DWORD)]
advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, POINTER(wintypes.HANDLE)]
advapi32.GetTokenInformation.argtypes = [
    wintypes.HANDLE, c_int, c_void_p, wintypes.DWORD, POINTER(wintypes.DWORD)]

shell32.SHGetPropertyStoreForWindow.argtypes = [wintypes.HWND, c_void_p, c_void_p]
_APP_ID = PROPERTYKEY(GUID("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"), 5)

SW_RESTORE = 9
STORE_WINDOWS = ("ApplicationFrameWindow", "Windows.UI.Core.CoreWindow")  # the frame and what is in it
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x80
WS_EX_TRANSPARENT = 0x20
DWMWA_EXTENDED_FRAME_BOUNDS, DWMWA_CLOAKED = 9, 14
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x8
TOKEN_ELEVATION = 20
MIN_WIDTH = 200  # smaller ones are tooltips and hidden helpers
FRONT_WAIT_S = 0.3
# The last three are what Nano's desktop app sets for pc-control
NOT_FOR_APPS = ("ELECTRON_RUN_AS_NODE", "NANO_PC_TOKEN", "NANO_DATA_HOME", "PYTHONUTF8", "PYTHONUNBUFFERED")
SHELL_WAIT_S = 15


class _FlashInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.UINT), ("hwnd", wintypes.HWND), ("flags", wintypes.DWORD),
                ("count", wintypes.UINT), ("timeout", wintypes.DWORD)]


class _ActivationManager(comtypes.IUnknown):
    _iid_ = GUID("{2e941141-7f97-4756-ba1d-9decde894a3d}")
    _methods_ = [COMMETHOD([], HRESULT, "ActivateApplication",
                           (["in"], c_wchar_p, "aumid"), (["in"], c_wchar_p, "args"),
                           (["in"], c_int, "options"), (["out"], POINTER(wintypes.DWORD), "pid"))]


_ACTIVATION_MANAGER = GUID("{45BA127D-10A8-46EA-8AB7-56EA9078943C}")


@dataclass(frozen=True)
class Window:
    hwnd: int
    rect: tuple[int, int, int, int]
    minimised: bool


@dataclass(frozen=True)
class Focus:
    process: str
    editable: bool
    password: bool
    rect: tuple[int, int, int, int] = (0, 0, 0, 0)
    name: str = ""


def _is_editable(control: uia.Control) -> bool:
    if control.ControlTypeName not in ("EditControl", "DocumentControl", "ComboBoxControl"):
        return False
    value = control.GetPattern(uia.PatternId.ValuePattern)
    if value is not None:
        return not value.IsReadOnly  # a web page is a read-only document
    return control.ControlTypeName == "EditControl"


def _pid(hwnd: int) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def process_name(pid: int) -> str:
    return Path(process_path(pid)).name


def process_path(pid: int) -> str:
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        path = ctypes.create_unicode_buffer(size.value)
        ok = kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size))
        return path.value if ok else ""
    finally:
        kernel32.CloseHandle(handle)


@contextmanager
def at_the_front() -> Iterator[None]:
    """Windows lets only the front window's own thread decide about the front, so join it briefly."""
    me = kernel32.GetCurrentThreadId()
    front = user32.GetForegroundWindow()
    owner = user32.GetWindowThreadProcessId(front, None) if front else 0
    joined = bool(owner and owner != me and user32.AttachThreadInput(me, owner, True))
    try:
        yield
    finally:
        if joined:
            user32.AttachThreadInput(me, owner, False)


def frame(hwnd: int) -> tuple[int, int, int, int]:
    """The window as you see it: its rectangle without the invisible edges Windows adds for resizing."""
    r = wintypes.RECT()
    if dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r)):
        user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _cloaked(hwnd: int) -> bool:
    """Counts as visible for Windows, but you cannot see it."""
    value = wintypes.DWORD()
    dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(value), 4)
    return bool(value.value)


def _left_behind(hwnd: int) -> bool:
    """What Windows keeps of a Store app that was closed. Other cloaked windows are on another desktop of yours."""
    name = ctypes.create_unicode_buffer(32)
    user32.GetClassNameW(hwnd, name, 32)
    return name.value in STORE_WINDOWS and not user32.IsIconic(hwnd) and _cloaked(hwnd)


def windows_above(hwnd: int) -> list[int]:
    """Every window you can see in front of this one. Click-through ones, such as Nano's cursor, do not count."""
    above: list[int] = []

    def visit(other, _):
        if other == hwnd:
            return False
        if (user32.IsWindowVisible(other) and not user32.IsIconic(other) and not _cloaked(other)
                and not user32.GetWindowLongW(other, GWL_EXSTYLE) & WS_EX_TRANSPARENT):
            above.append(other)
        return True

    user32.EnumWindows(_EnumProc(visit), 0)
    return above


def _window_id(hwnd: int) -> str:
    """The app id a window carries. Store apps are drawn by another program, so this is all that tells them apart."""
    try:
        store = POINTER(IPropertyStore)()
        shell32.SHGetPropertyStoreForWindow(hwnd, ctypes.byref(IPropertyStore._iid_), ctypes.byref(store))
        return str(store.GetValue(ctypes.byref(_APP_ID)).GetValue() or "")
    except (comtypes.COMError, OSError, ValueError):
        return ""


def _launch(args: list[str], env: dict[str, str]) -> subprocess.Popen:
    """Starts a program that stays open when Nano's desktop app quits and ends everything in its job."""
    apart = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        return subprocess.Popen(
            args, env=env, cwd=Path.home(), creationflags=apart | subprocess.CREATE_BREAKAWAY_FROM_JOB)
    except PermissionError:  # started by hand, inside a job that nothing may leave
        return subprocess.Popen(args, env=env, cwd=Path.home(), creationflags=apart)


def _open_in_shell(target: str, env: dict[str, str]) -> None:
    # os.startfile has no way out of the job, so a second Python outside it does the opening
    helper = _launch([sys.executable, "-I", "-c", "import os, sys; os.startfile(sys.argv[1])", target], env)
    try:
        if helper.wait(SHELL_WAIT_S):
            raise FileNotFoundError(target)
    except subprocess.TimeoutExpired:
        pass  # Windows is still asking you something


class Desktop:
    def windows(self, process: str) -> list[Window]:
        """A program's windows, the one used last first."""
        return self._windows(lambda path, hwnd: Path(path).name.lower() == process.lower())

    def windows_of(self, app: App) -> list[Window]:
        """An app's windows, the one used last first."""
        sure = self._windows(lambda path, hwnd: owns(app, path, "") == 2 or bool(app.aumid) and _window_id(hwnd) == app.aumid)
        return sure or self._windows(lambda path, hwnd: owns(app, path, "") == 1)

    def _windows(self, wanted: Callable[[str, int], bool]) -> list[Window]:
        found: list[Window] = []
        paths: dict[int, str] = {}

        def visit(hwnd, _):
            if not user32.IsWindowVisible(hwnd) or user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
                return True
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            minimised = bool(user32.IsIconic(hwnd))
            if not minimised and rect.right - rect.left <= MIN_WIDTH:
                return True
            pid = _pid(hwnd)
            if pid not in paths:
                paths[pid] = process_path(pid)
            if wanted(paths[pid], hwnd) and not _left_behind(hwnd):
                found.append(Window(hwnd, (rect.left, rect.top, rect.right, rect.bottom), minimised))
            return True

        user32.EnumWindows(_EnumProc(visit), 0)  # goes from front to back
        return found

    def start(self, start: Start) -> None:
        if not (start.shell or start.aumid or start.exe):
            raise FileNotFoundError("not installed")
        # an Electron app started with this variable runs as plain Node and shows no window
        env = {k: v for k, v in os.environ.items() if k not in NOT_FOR_APPS}
        if start.shell:
            _open_in_shell(f"shell:AppsFolder\\{start.shell}", env)
            return
        if start.aumid:
            try:
                manager = comtypes.CoCreateInstance(_ACTIVATION_MANAGER, interface=_ActivationManager)
                manager.ActivateApplication(start.aumid, start.args, 0)
            except comtypes.COMError as exc:
                raise FileNotFoundError(start.aumid) from exc
            return
        _launch([os.path.expandvars(start.exe), *shlex.split(start.args)], env)

    def bring_forward(self, hwnd: int) -> bool:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        with at_the_front():
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        deadline = time.monotonic() + FRONT_WAIT_S
        while time.monotonic() < deadline:
            front = user32.GetForegroundWindow()
            if front and _pid(front) == _pid(hwnd):  # its own open dialog counts too
                return True
            time.sleep(0.01)
        return False

    def front_window(self) -> int:
        return user32.GetForegroundWindow() or 0

    def front_process(self) -> str:
        front = user32.GetForegroundWindow()
        return process_name(_pid(front)) if front else ""

    def focus(self) -> Focus | None:
        """The field that would receive keys now, or None when Windows cannot tell."""
        try:
            control = uia.GetFocusedControl()
            if control is None:
                return None
            r = control.BoundingRectangle
            return Focus(process_name(control.ProcessId), _is_editable(control), bool(control.IsPassword),
                         (r.left, r.top, r.right, r.bottom), control.Name or "")
        except (comtypes.COMError, OSError):
            return None

    def program(self, hwnd: int) -> str:
        """The full path of the program that owns a window."""
        return process_path(_pid(hwnd))

    def is_admin(self, hwnd: int) -> bool:
        """True also when Windows will not say: that happens for windows above our own rights."""
        process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, _pid(hwnd))
        if not process:
            return True
        token = wintypes.HANDLE()
        try:
            if not advapi32.OpenProcessToken(process, TOKEN_QUERY, ctypes.byref(token)):
                return True
            elevated, size = wintypes.DWORD(), wintypes.DWORD()
            ok = advapi32.GetTokenInformation(token, TOKEN_ELEVATION, ctypes.byref(elevated), 4, ctypes.byref(size))
            return not ok or bool(elevated.value)
        finally:
            if token:
                kernel32.CloseHandle(token)
            kernel32.CloseHandle(process)

    def flash(self, hwnd: int) -> None:
        info = _FlashInfo(ctypes.sizeof(_FlashInfo), hwnd, 0xF, 3, 0)  # window and taskbar, three times
        user32.FlashWindowEx(ctypes.byref(info))
