"""PC readings, their endpoint and the assistant's tool (017)."""

from __future__ import annotations

import json
import shutil
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from metrics import MetricsService  # noqa: E402
from tools import system_status  # noqa: E402

SNAPSHOT = {
    "cpu": 12.34,
    "ram": {"percent": 50.04, "used": 8.0, "total": 16.0},
    "gpu": None,
    "disks": [{"name": "C", "total": 200.0, "free": 68.123, "percent": 65.9}],
    "net": {"down": 1.26, "up": None},
    "battery": None,
    "temperature": None,
}


def _service(reader, **options) -> MetricsService:
    return MetricsService(lambda: reader, interval=0.01, **options)


def _wait(condition) -> bool:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return False


class ServiceTests(unittest.TestCase):
    def test_sampling_stops_when_nobody_asks_and_old_values_are_dropped(self):
        calls = []
        service = _service(lambda: calls.append(1) or SNAPSHOT, idle=0.05)
        self.assertEqual(service.wait(), SNAPSHOT)
        self.assertTrue(_wait(lambda: not service._running))
        seen = len(calls)
        time.sleep(0.05)
        self.assertEqual(len(calls), seen)
        self.assertIsNone(service._latest)
        self.assertEqual(service.wait(), SNAPSHOT)

    def test_many_callers_share_one_sampler(self):
        started = []

        def factory():
            started.append(1)
            return lambda: SNAPSHOT

        service = MetricsService(factory, interval=0.01)
        threads = [threading.Thread(target=service.wait) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(started), 1)

    def test_a_failed_reading_is_unavailable_and_then_recovers(self):
        results = iter([OSError("gone"), SNAPSHOT])

        def reader():
            result = next(results, SNAPSHOT)
            if isinstance(result, Exception):
                raise result
            return result

        self.assertEqual(_service(reader).wait(), SNAPSHOT)


class EndpointTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(server.app, base_url="http://127.0.0.1:8000")

    def _get(self, service, **options):
        with mock.patch.object(server, "get_metrics_service", return_value=service):
            return self.client.get("/metrics", **options)

    def test_states(self):
        service = _service(lambda: SNAPSHOT)
        service.wait()
        response = self._get(service)
        self.assertEqual(response.json(), {"state": "ok", **SNAPSHOT})
        self.assertEqual(response.headers["cache-control"], "no-store")
        with mock.patch("metrics.service.sys.platform", "linux"):
            self.assertEqual(self._get(MetricsService()).json(), {"state": "unsupported"})
        blocked = threading.Event()
        self.addCleanup(blocked.set)
        self.assertEqual(self._get(_service(blocked.wait)).json(), {"state": "starting"})

    def test_foreign_host_is_refused(self):
        service = mock.Mock(supported=True)
        for host in ("evil.example", "127.0.0.1.evil.example", "192.168.1.5:8000"):
            with self.subTest(host=host):
                self.assertEqual(self._get(service, headers={"Host": host}).status_code, 403)
        service.latest.assert_not_called()
        self.assertEqual(
            self._get(_service(lambda: SNAPSHOT), headers={"Host": "localhost:8000"}).status_code, 200
        )


class ToolTests(unittest.TestCase):
    def _call(self, service):
        with mock.patch.object(system_status, "get_metrics_service", return_value=service):
            return json.loads(system_status.get_system_status.invoke({}))

    def test_real_readings_with_missing_ones_as_null(self):
        result = self._call(_service(lambda: SNAPSHOT))
        self.assertTrue(result["ok"])
        self.assertEqual(result["disks"][0]["free_gb"], 68.1)
        self.assertEqual(result["processor_percent"], 12.3)
        self.assertIsNone(result["temperature_celsius"])
        self.assertIsNone(result["graphics_percent"])

    def test_failures_are_reported_not_guessed(self):
        self.assertEqual(self._call(mock.Mock(supported=False))["error"], "unsupported_platform")
        broken = mock.Mock(supported=True)
        broken.wait.return_value = None
        self.assertEqual(self._call(broken), {"ok": False, "error": "readings_unavailable"})

    def test_the_agent_has_the_tool_and_is_told_when_to_use_it(self):
        from prompt import SystemPrompt

        source = (ROOT / "src" / "agent" / "graph.py").read_text(encoding="utf-8")
        self.assertIn("SYSTEM_STATUS_TOOLS", source)
        self.assertIn("call get_system_status every time", SystemPrompt().get_system_message().content)


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class WindowsReadingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from metrics.windows import WindowsReader

        cls.snapshot = WindowsReader().read()

    def test_values_are_plausible_and_disks_match_windows(self):
        self.assertTrue(0 < self.snapshot["ram"]["percent"] < 100)
        self.assertTrue(self.snapshot["cpu"] is None or 0 <= self.snapshot["cpu"] <= 100)
        self.assertTrue(self.snapshot["disks"])
        for disk in self.snapshot["disks"]:
            free = shutil.disk_usage(f"{disk['name']}:\\").free / 1024**3
            self.assertAlmostEqual(disk["free"], free, delta=0.5)

    def test_gpu_takes_the_busiest_engine_across_processes(self):
        from metrics.windows import gpu_percent

        rows = [("pid_1_luid_0_eng_0", 20.0), ("pid_2_luid_0_eng_0", 15.0), ("pid_1_luid_0_eng_1", 30.0)]
        self.assertEqual(gpu_percent(rows), 35.0)
        self.assertIsNone(gpu_percent(None))


if __name__ == "__main__":
    unittest.main()
