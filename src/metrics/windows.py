"""Windows readings through performance counters.  Imported on Windows only.

A reading Windows does not provide is ``None``; it is never estimated.
"""

from __future__ import annotations

import ctypes as C
import re
import shutil
import time
from collections import defaultdict
from ctypes import wintypes as W
from typing import Any

GIB = 1024**3
_FIXED_DRIVE = 3
_MORE_DATA_FORMAT = 0x200 | 0x8000  # as double, not capped at 100

_k32 = C.WinDLL("kernel32")
_pdh = C.WinDLL("pdh")


class _MemoryStatus(C.Structure):
    _fields_ = (
        ("length", W.DWORD),
        ("load", W.DWORD),
        ("total", C.c_ulonglong),
        ("available", C.c_ulonglong),
        ("rest", C.c_ulonglong * 5),
    )


class _PowerStatus(C.Structure):
    _fields_ = (
        ("ac", C.c_ubyte),
        ("flag", C.c_ubyte),
        ("percent", C.c_ubyte),
        ("saver", C.c_ubyte),
        ("life", W.DWORD),
        ("full", W.DWORD),
    )


class _Value(C.Structure):
    _fields_ = (("status", W.DWORD), ("value", C.c_double))


class _Item(C.Structure):
    _fields_ = (("name", W.LPWSTR), ("formatted", _Value))


_pdh.PdhOpenQueryW.argtypes = (W.LPCWSTR, C.c_void_p, C.POINTER(C.c_void_p))
_pdh.PdhAddEnglishCounterW.argtypes = (
    C.c_void_p,
    W.LPCWSTR,
    C.c_void_p,
    C.POINTER(C.c_void_p),
)
_pdh.PdhCollectQueryData.argtypes = (C.c_void_p,)
_pdh.PdhCloseQuery.argtypes = (C.c_void_p,)
_pdh.PdhGetFormattedCounterArrayW.argtypes = (
    C.c_void_p,
    W.DWORD,
    C.POINTER(W.DWORD),
    C.POINTER(W.DWORD),
    C.c_void_p,
)

Rows = list[tuple[str, float]] | None


class _Counters:
    PATHS = {
        # "Utility" is the figure Task Manager shows as processor load.
        "cpu": r"\Processor Information(_Total)\% Processor Utility",
        "gpu": r"\GPU Engine(*)\Utilization Percentage",
        "down": r"\Network Interface(*)\Bytes Received/sec",
        "up": r"\Network Interface(*)\Bytes Sent/sec",
    }

    def __init__(self) -> None:
        self._query = C.c_void_p()
        self._handles: dict[str, C.c_void_p] = {}
        if _pdh.PdhOpenQueryW(None, None, C.byref(self._query)):
            raise OSError("Windows performance counters are not available")
        for key, path in self.PATHS.items():
            handle = C.c_void_p()
            if _pdh.PdhAddEnglishCounterW(self._query, path, None, C.byref(handle)) == 0:
                self._handles[key] = handle

    def __del__(self) -> None:
        if self._query:
            _pdh.PdhCloseQuery(self._query)

    def collect(self) -> None:
        _pdh.PdhCollectQueryData(self._query)

    def rows(self, key: str) -> Rows:
        handle = self._handles.get(key)
        if handle is None:
            return None
        size, count = W.DWORD(0), W.DWORD(0)
        args = (handle, _MORE_DATA_FORMAT, C.byref(size), C.byref(count))
        _pdh.PdhGetFormattedCounterArrayW(*args, None)
        if not size.value:
            return None
        buffer = C.create_string_buffer(size.value)
        if _pdh.PdhGetFormattedCounterArrayW(*args, buffer):
            return None
        items = C.cast(buffer, C.POINTER(_Item))
        return [
            (items[i].name, items[i].formatted.value)
            for i in range(count.value)
            if items[i].formatted.status in (0, 1)
        ] or None


def gpu_percent(rows: Rows) -> float | None:
    """Add up processes per engine and take the busiest, as Task Manager does."""

    if not rows:
        return None
    engines: defaultdict[str, float] = defaultdict(float)
    for name, value in rows:
        engines[re.sub(r"^pid_\d+_", "", name)] += value
    return min(100.0, max(engines.values()))


def _megabits(rows: Rows) -> float | None:
    return sum(value for _, value in rows) * 8 / 1e6 if rows else None


def _memory() -> dict[str, float] | None:
    status = _MemoryStatus(length=C.sizeof(_MemoryStatus))
    if not _k32.GlobalMemoryStatusEx(C.byref(status)) or not status.total:
        return None
    used = status.total - status.available
    return {
        "percent": used / status.total * 100,
        "used": used / GIB,
        "total": status.total / GIB,
    }


def _disks() -> list[dict[str, Any]]:
    disks = []
    mask = _k32.GetLogicalDrives()
    for index in range(26):
        root = f"{chr(65 + index)}:\\"
        if not mask >> index & 1 or _k32.GetDriveTypeW(root) != _FIXED_DRIVE:
            continue
        try:
            usage = shutil.disk_usage(root)
        except OSError:  # locked, or removed since the mask was read
            continue
        disks.append(
            {
                "name": root[0],
                "total": usage.total / GIB,
                "free": usage.free / GIB,
                "percent": (usage.total - usage.free) / usage.total * 100,
            }
        )
    return disks


def _battery() -> dict[str, Any] | None:
    power = _PowerStatus()
    if not _k32.GetSystemPowerStatus(C.byref(power)) or power.flag & 128 or power.percent > 100:
        return None
    return {"percent": power.percent, "charging": power.ac == 1}


class WindowsReader:
    def __init__(self) -> None:
        self._counters = _Counters()
        # Rates are the difference between two collections.
        self._counters.collect()
        time.sleep(1)

    def read(self) -> dict[str, Any]:
        self._counters.collect()
        cpu = self._counters.rows("cpu")
        return {
            "cpu": min(100.0, cpu[0][1]) if cpu else None,
            "ram": _memory(),
            "gpu": gpu_percent(self._counters.rows("gpu")),
            "disks": _disks(),
            "net": {
                "down": _megabits(self._counters.rows("down")),
                "up": _megabits(self._counters.rows("up")),
            },
            "battery": _battery(),
            # Windows' own thermal zone is often a fixed placeholder.
            "temperature": None,
        }
