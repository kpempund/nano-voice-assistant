"""Load of the machine that runs Nano, for the System panel.

In Docker Desktop /proc describes Docker's VM, not Windows, so CPU and RAM come from
services/host-stats there; when it is not running they are None rather than the VM's numbers.
The GPU is passed through whole, so its numbers are the real card's.
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

import httpx

PROC = Path("/proc")
CACHE_TTL_S = 1.0
GPU_TIMEOUT_S = 2.0
HOST_TIMEOUT_S = 1.5
_GPU_QUERY = (
    "nvidia-smi",
    "--query-gpu=utilization.gpu,memory.used,memory.total",
    "--format=csv,noheader,nounits",
)


def parse_cpu(stat: str) -> tuple[int, int]:
    """(busy, total) jiffies from the first line of /proc/stat."""
    # user nice system idle iowait irq softirq steal; guest time is already inside user.
    values = [int(v) for v in stat.splitlines()[0].split()[1:9]]
    total = sum(values)
    return total - values[3] - values[4], total


def parse_ram(meminfo: str) -> dict[str, float]:
    kb = {}
    for line in meminfo.splitlines():
        name, _, rest = line.partition(":")
        if name in ("MemTotal", "MemAvailable"):
            kb[name] = int(rest.split()[0])
    total, available = kb["MemTotal"], kb["MemAvailable"]
    return {"used_gb": round((total - available) / 2**20, 1), "total_gb": round(total / 2**20, 1)}


def parse_gpu(csv: str) -> dict[str, float]:
    pct, used, total = (float(v) for v in csv.strip().splitlines()[0].split(","))
    return {
        "pct": round(pct),
        "vram_used_gb": round(used / 1024, 1),
        "vram_total_gb": round(total / 1024, 1),
    }


async def _read_gpu() -> dict[str, float] | None:
    try:
        proc = await asyncio.create_subprocess_exec(
            *_GPU_QUERY, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
        )
    except (OSError, NotImplementedError):
        return None
    try:
        async with asyncio.timeout(GPU_TIMEOUT_S):
            out, _ = await proc.communicate()
        return parse_gpu(out.decode())
    except TimeoutError:
        proc.kill()
        return None
    except (ValueError, IndexError):
        return None


class SystemMonitor:
    """Reads the current load. Anything the machine cannot report is None."""

    def __init__(self, proc: Path = PROC, *, host_stats_url: str = "") -> None:
        self._host_stats_url = host_stats_url
        self._proc = proc
        self._started = time.monotonic()
        self._lock = asyncio.Lock()
        self._last_cpu: tuple[int, int] | None = None
        self._cached: dict[str, Any] | None = None
        self._cached_at = 0.0

    def _cpu_sample(self) -> tuple[int, int] | None:
        try:
            return parse_cpu((self._proc / "stat").read_text())
        except (OSError, ValueError, IndexError):
            return None

    async def _cpu_pct(self) -> int | None:
        if self._last_cpu is None:
            self._last_cpu = self._cpu_sample()
            await asyncio.sleep(0.2)
        now = self._cpu_sample()
        if now is None or self._last_cpu is None:
            return None
        busy, total = now[0] - self._last_cpu[0], now[1] - self._last_cpu[1]
        self._last_cpu = now
        return round(100 * busy / total) if total > 0 else 0

    def _ram(self) -> dict[str, float] | None:
        try:
            return parse_ram((self._proc / "meminfo").read_text())
        except (OSError, ValueError, KeyError, IndexError):
            return None

    async def _load(self) -> dict[str, Any]:
        if not self._host_stats_url:
            return {"cpu_pct": await self._cpu_pct(), "ram": self._ram()}
        try:
            async with httpx.AsyncClient(timeout=HOST_TIMEOUT_S) as client:
                resp = await client.get(self._host_stats_url)
            resp.raise_for_status()
            body = resp.json()
            return {"cpu_pct": body["cpu_pct"], "ram": body["ram"]}
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return {"cpu_pct": None, "ram": None}

    async def read(self) -> dict[str, Any]:
        async with self._lock:
            now = time.monotonic()
            if self._cached is None or now - self._cached_at >= CACHE_TTL_S:
                load, gpu = await asyncio.gather(self._load(), _read_gpu())
                self._cached = {**load, "gpu": gpu}
                self._cached_at = time.monotonic()
            return {**self._cached, "uptime_s": round(now - self._started)}
