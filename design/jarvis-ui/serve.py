"""Local server for the UI prototype: static files plus live Windows readings.

Run:  python serve.py     then open http://localhost:8765/camera.html

Standard library only. Read-only, bound to 127.0.0.1, nothing is stored. Readings are
taken only while a page is asking for them. A reading Windows cannot provide is null.
"""

import ctypes as C
import json
import re
import shutil
import sys
import threading
import time
from collections import defaultdict
from ctypes import wintypes as W
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = 8765
HOSTS = {f"localhost:{PORT}", f"127.0.0.1:{PORT}"}
GIB = 1024**3

if sys.platform != "win32":
    sys.exit("This prototype reads Windows counters, so run it with Windows Python (not WSL).")

k32, pdh = C.WinDLL("kernel32"), C.WinDLL("pdh")


class MemoryStatus(C.Structure):
    _fields_ = [("length", W.DWORD), ("load", W.DWORD)] + [
        (n, C.c_ulonglong) for n in ("total", "avail", "tp", "ap", "tv", "av", "ae")
    ]


class PowerStatus(C.Structure):
    _fields_ = [(n, C.c_ubyte) for n in ("ac", "flag", "percent", "saver")] + [
        ("life", W.DWORD), ("full", W.DWORD)
    ]


class Value(C.Structure):
    _fields_ = [("status", W.DWORD), ("value", C.c_double)]


class Item(C.Structure):
    _fields_ = [("name", W.LPWSTR), ("fmt", Value)]


pdh.PdhOpenQueryW.argtypes = [W.LPCWSTR, C.c_void_p, C.POINTER(C.c_void_p)]
pdh.PdhAddEnglishCounterW.argtypes = [C.c_void_p, W.LPCWSTR, C.c_void_p, C.POINTER(C.c_void_p)]
pdh.PdhCollectQueryData.argtypes = [C.c_void_p]
pdh.PdhGetFormattedCounterArrayW.argtypes = [
    C.c_void_p, W.DWORD, C.POINTER(W.DWORD), C.POINTER(W.DWORD), C.c_void_p
]


class Counters:
    PATHS = {
        "cpu": r"\Processor Information(_Total)\% Processor Utility",  # what Task Manager shows
        "gpu": r"\GPU Engine(*)\Utilization Percentage",
        "down": r"\Network Interface(*)\Bytes Received/sec",
        "up": r"\Network Interface(*)\Bytes Sent/sec",
    }

    def __init__(self):
        self.query, self.handles = C.c_void_p(), {}
        if pdh.PdhOpenQueryW(None, None, C.byref(self.query)):
            raise OSError("Windows performance counters are not available")
        for key, path in self.PATHS.items():
            handle = C.c_void_p()
            if pdh.PdhAddEnglishCounterW(self.query, path, None, C.byref(handle)) == 0:
                self.handles[key] = handle

    def collect(self):
        pdh.PdhCollectQueryData(self.query)

    def read(self, key):
        """Return [(instance, value)], or None when the counter gives nothing."""
        handle = self.handles.get(key)
        if handle is None:
            return None
        size, count, fmt = W.DWORD(0), W.DWORD(0), 0x200 | 0x8000  # double, no cap at 100
        pdh.PdhGetFormattedCounterArrayW(handle, fmt, C.byref(size), C.byref(count), None)
        if not size.value:
            return None
        buf = C.create_string_buffer(size.value)
        if pdh.PdhGetFormattedCounterArrayW(handle, fmt, C.byref(size), C.byref(count), buf):
            return None
        items = C.cast(buf, C.POINTER(Item))
        rows = [(items[i].name, items[i].fmt.value) for i in range(count.value) if items[i].fmt.status in (0, 1)]
        return rows or None


def gpu_percent(rows):
    """Add up processes per engine, then take the busiest engine, as Task Manager does."""
    if rows is None:
        return None
    engines = defaultdict(float)
    for name, value in rows:
        engines[re.sub(r"^pid_\d+_", "", name)] += value
    return min(100.0, max(engines.values()))


def snapshot(counters):
    cpu, down, up = counters.read("cpu"), counters.read("down"), counters.read("up")
    mem = MemoryStatus(length=C.sizeof(MemoryStatus))
    k32.GlobalMemoryStatusEx(C.byref(mem))
    disks, mask = [], k32.GetLogicalDrives()
    for i in range(26):
        root = f"{chr(65 + i)}:\\"
        if mask >> i & 1 and k32.GetDriveTypeW(root) == 3:  # fixed disks only
            try:
                use = shutil.disk_usage(root)
            except OSError:
                continue
            disks.append({"name": root[0], "total": use.total / GIB, "free": use.free / GIB,
                          "percent": (use.total - use.free) / use.total * 100})
    power = PowerStatus()
    k32.GetSystemPowerStatus(C.byref(power))
    has_battery = not power.flag & 128 and power.percent <= 100
    return {
        "cpu": min(100.0, cpu[0][1]) if cpu else None,
        "ram": {"percent": (mem.total - mem.avail) / mem.total * 100,
                "used": (mem.total - mem.avail) / GIB, "total": mem.total / GIB},
        "gpu": gpu_percent(counters.read("gpu")),
        "disks": disks,
        "net": {"down": sum(v for _, v in down) * 8 / 1e6 if down else None,
                "up": sum(v for _, v in up) * 8 / 1e6 if up else None},
        "battery": {"percent": power.percent, "charging": power.ac == 1} if has_battery else None,
        # Windows' own thermal zone is often a fixed placeholder, so it is not reported.
        "temperature": None,
    }


class Sampler:
    def __init__(self):
        self.latest, self.asked, self.wake = None, 0.0, threading.Event()
        threading.Thread(target=self.run, daemon=True).start()

    def get(self):
        self.asked = time.monotonic()
        self.wake.set()
        return self.latest

    def run(self):
        counters = Counters()
        while True:
            if time.monotonic() - self.asked > 6:  # no page open: stop reading
                self.latest = None
                self.wake.clear()
                self.wake.wait()
                counters.collect()  # rates need a fresh starting point
                time.sleep(1)
            try:
                counters.collect()
                self.latest = snapshot(counters)
            except Exception as error:  # keep serving; the page shows readings as unavailable  # noqa: BLE001 - one failed reading must not stop the rest
                self.latest = None
                print("reading failed:", error, file=sys.stderr)
            time.sleep(1.5)


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        # Refuse other host names so a website cannot reach this through DNS tricks.
        if self.headers.get("Host") not in HOSTS:
            return self.send_error(403)
        if self.path.split("?")[0] != "/metrics":
            return super().do_GET()
        data = sampler.get()
        body = json.dumps(data or {"starting": True}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    sampler = Sampler()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), partial(Handler, directory=str(Path(__file__).parent)))
    print(f"http://localhost:{PORT}/camera.html", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
