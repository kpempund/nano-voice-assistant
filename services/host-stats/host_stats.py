"""CPU and RAM of the whole Windows machine, for Nano's System panel.

Docker Desktop runs containers in a VM, so the api container cannot see these itself.
Standard library only. Serves JSON on http://127.0.0.1:8090/ (this machine only).
"""

from __future__ import annotations

import ctypes
import json
import time
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, HTTPServer

PORT = 8090
# The counter Task Manager shows. It can pass 100 while the CPU boosts.
CPU_COUNTER = r"\Processor Information(_Total)\% Processor Utility"
PDH_FMT_DOUBLE = 0x200


class _CounterValue(ctypes.Structure):
    _fields_ = [("status", wintypes.DWORD), ("value", ctypes.c_double)]


class _MemoryStatus(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD)] + [
        (name, ctypes.c_ulonglong)
        for name in ("total", "available", "page_total", "page_free", "virt_total", "virt_free", "ext")
    ]


class Cpu:
    """Average load since the previous read."""

    def __init__(self) -> None:
        self._pdh = ctypes.WinDLL("pdh")
        self._query = ctypes.c_void_p()
        self._counter = ctypes.c_void_p()
        self._check(self._pdh.PdhOpenQueryW(None, None, ctypes.byref(self._query)))
        self._check(
            self._pdh.PdhAddEnglishCounterW(self._query, CPU_COUNTER, None, ctypes.byref(self._counter))
        )
        self._check(self._pdh.PdhCollectQueryData(self._query))
        time.sleep(0.5)

    @staticmethod
    def _check(status: int) -> None:
        if status != 0:
            raise OSError(f"PDH error {status & 0xFFFFFFFF:#x}")

    def read(self) -> int:
        self._check(self._pdh.PdhCollectQueryData(self._query))
        out = _CounterValue()
        self._check(
            self._pdh.PdhGetFormattedCounterValue(self._counter, PDH_FMT_DOUBLE, None, ctypes.byref(out))
        )
        return round(min(100.0, max(0.0, out.value)))


def read_ram() -> dict[str, float]:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    status = _MemoryStatus(length=ctypes.sizeof(_MemoryStatus))
    if not kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise ctypes.WinError(ctypes.get_last_error())
    installed_kb = ctypes.c_ulonglong()
    # Installed memory (24 GB) rather than what is left after hardware reserves some (23.2 GB).
    if kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(installed_kb)):
        total = installed_kb.value * 1024
    else:
        total = status.total
    return {
        "used_gb": round((status.total - status.available) / 2**30, 1),
        "total_gb": round(total / 2**30, 1),
    }


class Server(HTTPServer):
    allow_reuse_address = False  # a second copy must fail to start, not share the port


def main() -> None:
    cpu = Cpu()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            try:
                body = json.dumps({"cpu_pct": cpu.read(), "ram": read_ram()}).encode()
            except OSError as err:
                self.send_error(503, str(err))
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: object) -> None:
            pass  # pythonw has no console

    Server(("127.0.0.1", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
