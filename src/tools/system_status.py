"""Read-only tool that answers questions about this PC from live readings."""

from __future__ import annotations

import json
from typing import Any

from langchain_core.tools import tool

from metrics import get_metrics_service


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


def _summary(snapshot: dict[str, Any]) -> dict[str, Any]:
    ram, battery = snapshot["ram"], snapshot["battery"]
    return {
        "ok": True,
        "processor_percent": _round(snapshot["cpu"]),
        "graphics_percent": _round(snapshot["gpu"]),
        "memory": ram
        and {
            "used_percent": _round(ram["percent"]),
            "used_gb": _round(ram["used"]),
            "total_gb": _round(ram["total"]),
        },
        "disks": [
            {
                "drive": disk["name"],
                "free_gb": _round(disk["free"]),
                "total_gb": _round(disk["total"]),
                "used_percent": _round(disk["percent"]),
            }
            for disk in snapshot["disks"]
        ],
        "network_megabits_per_second": {
            "download": _round(snapshot["net"]["down"]),
            "upload": _round(snapshot["net"]["up"]),
        },
        "battery": battery,
        "temperature_celsius": snapshot["temperature"],
        "note": "null means this PC does not provide the reading.",
    }


@tool
def get_system_status() -> str:
    """Read this PC's current processor, memory, disk space, network, battery and
    graphics load. Read-only. Use it for any question about how the user's
    computer is doing, how much space or memory is free, or its temperature.
    """

    service = get_metrics_service()
    if not service.supported:
        return json.dumps({"ok": False, "error": "unsupported_platform"})
    snapshot = service.wait()
    if snapshot is None:
        return json.dumps({"ok": False, "error": "readings_unavailable"})
    return json.dumps(_summary(snapshot))


SYSTEM_STATUS_TOOLS = [get_system_status]
