"""Machine and hardware information.

We report only cheap facts at startup. Heavy AI frameworks are detected, not
imported, so the backend starts quickly on a weak laptop.
"""

from __future__ import annotations

import importlib.util
import os
import platform
import shutil
import sys
from pathlib import Path


def _total_memory_gb() -> float | None:
    """Return total RAM in GB when the operating system exposes it."""
    if sys.platform == "win32":
        try:
            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [
                    ("length", ctypes.c_ulong),
                    ("memory_load", ctypes.c_ulong),
                    ("total_phys", ctypes.c_ulonglong),
                    ("avail_phys", ctypes.c_ulonglong),
                    ("total_page_file", ctypes.c_ulonglong),
                    ("avail_page_file", ctypes.c_ulonglong),
                    ("total_virtual", ctypes.c_ulonglong),
                    ("avail_virtual", ctypes.c_ulonglong),
                    ("avail_extended_virtual", ctypes.c_ulonglong),
                ]

            status = MemoryStatus()
            status.length = ctypes.sizeof(MemoryStatus)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return round(status.total_phys / (1024**3), 1)
        except Exception:  # pragma: no cover - platform specific
            return None
        return None

    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("MemTotal:"):
                kilobytes = int(line.split()[1])
                return round(kilobytes / (1024**2), 1)
    return None


def system_info() -> dict:
    """Return a small, JSON-safe description of the computer."""
    return {
        "platform": platform.system(),
        "platform_release": platform.release(),
        "python": platform.python_version(),
        "cpu_count": os.cpu_count() or 1,
        "ram_gb": _total_memory_gb(),
        "disk_free_gb": round(
            shutil.disk_usage(Path(__file__).resolve().parents[2]).free / (1024**3), 1
        ),
        "torch_installed": importlib.util.find_spec("torch") is not None,
        "cuda_expected": importlib.util.find_spec("torch") is not None
        and importlib.util.find_spec("torch.cuda") is not None,
    }
