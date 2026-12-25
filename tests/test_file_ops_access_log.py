"""Regression tests for confirmation-token secrecy in Uvicorn access logs."""

from __future__ import annotations

import http.client
import logging
import runpy
import socket
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(SRC))

import core  # noqa: E402
import file_ops  # noqa: E402
import server  # noqa: E402
import uvicorn  # noqa: E402
from tests.test_file_ops_support import temporary_service  # noqa: E402

SENTINEL = "SENTINEL_CAPABILITY_TOKEN_0123456789abcdef"


class _CaptureAccessLog(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class ManualEntryPointTests(unittest.TestCase):
    def test_manual_entrypoint_disables_access_logging(self):
        with mock.patch("uvicorn.run") as run, mock.patch(
            "helper.concurrency.enforce_single_worker", lambda: None
        ):
            runpy.run_path(str(SRC / "server.py"), run_name="__main__")

        run.assert_called_once()
        args, kwargs = run.call_args
        self.assertEqual(args, ("server:app",))
        self.assertIs(kwargs["access_log"], False)
        self.assertEqual(kwargs["host"], "127.0.0.1")
        self.assertEqual(kwargs["workers"], 1)

    def test_launch_helper_is_single_worker_localhost_and_no_access_log(self):
        kwargs = server._uvicorn_launch_kwargs()
        self.assertEqual(kwargs["host"], "127.0.0.1")
        self.assertEqual(kwargs["workers"], 1)
        self.assertIs(kwargs["access_log"], False)


class DocumentedCommandTests(unittest.TestCase):
    def test_documented_uvicorn_commands_disable_access_logging(self):
        for path in (
            ROOT / "README.md",
            ROOT / "specs" / "001-secure-file-operations" / "quickstart.md",
        ):
            with self.subTest(path=path):
                commands = [
                    line.strip()
                    for line in path.read_text(encoding="utf-8").splitlines()
                    if "uvicorn server:app" in line
                ]
                self.assertTrue(commands, f"no uvicorn command found in {path}")
                for command in commands:
                    self.assertIn("--no-access-log", command, command)


class ApplicationLoggerTests(unittest.TestCase):
    def test_application_loggers_do_not_reference_confirmation_secrets(self):
        secret_terms = ("confirmation_id", "confirmation_token", "preview_digest", "preview")
        offenders: list[str] = []
        for path in SRC.rglob("*.py"):
            for line_number, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(), start=1
            ):
                if "logger." in line and any(term in line for term in secret_terms):
                    offenders.append(f"{path}:{line_number}: {line.strip()}")
        self.assertEqual(offenders, [])


class AccessLogTokenTests(unittest.TestCase):
    def setUp(self):
        self._context = temporary_service()
        self.service, self.root, _store, _sessions = self._context.__enter__()
        self._previous_service = file_ops.get_service()
        file_ops.set_service(self.service)
        self._patches = [
            mock.patch.object(core, "init", lambda **kwargs: None),
            mock.patch.object(core, "is_initialized", lambda: False),
            mock.patch.object(core, "_ensure_initialized", lambda: None),
        ]
        for patch in self._patches:
            patch.start()

    def tearDown(self):
        for patch in reversed(self._patches):
            patch.stop()
        file_ops.set_service(self._previous_service)
        self._context.__exit__(None, None, None)

    def _pending_update(self, path: str) -> str:
        self.service.create(path, "old")
        with mock.patch(
            "file_ops.confirmations.secrets.token_urlsafe", return_value=SENTINEL
        ):
            self.service.update_request(path, "new")
        view = self.service.take_pending_views()[0]
        self.assertEqual(view.confirmation_id, SENTINEL)
        return SENTINEL

    def _request_confirmation(self, token: str, *, access_log: bool) -> list[str]:
        capture = _CaptureAccessLog()
        access_logger = logging.getLogger("uvicorn.access")
        previous_level = access_logger.level
        previous_propagate = access_logger.propagate
        access_logger.addHandler(capture)
        access_logger.setLevel(logging.INFO)
        access_logger.propagate = False

        port = _free_port()
        config = uvicorn.Config(
            server.app,
            host="127.0.0.1",
            port=port,
            access_log=access_log,
            log_config=None,
            lifespan="on",
        )
        http_server = uvicorn.Server(config)
        thread = threading.Thread(target=http_server.run, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10.0
            while not http_server.started:
                if not thread.is_alive():
                    self.fail("Uvicorn exited before startup completed")
                if time.monotonic() >= deadline:
                    self.fail("Uvicorn did not start within 10 seconds")
                time.sleep(0.02)

            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            try:
                connection.request("GET", f"/confirmations/{token}")
                response = connection.getresponse()
                body = response.read()
                self.assertEqual(response.status, 200, body)
            finally:
                connection.close()
        finally:
            http_server.should_exit = True
            thread.join(timeout=10)
            access_logger.removeHandler(capture)
            access_logger.setLevel(previous_level)
            access_logger.propagate = previous_propagate

        self.assertFalse(thread.is_alive(), "Uvicorn did not stop cleanly")
        return capture.messages

    def test_confirmation_token_is_not_written_to_access_log(self):
        token = self._pending_update("a.txt")

        self.assertIs(server._uvicorn_launch_kwargs()["access_log"], False)
        messages = self._request_confirmation(
            token, access_log=server._uvicorn_launch_kwargs()["access_log"]
        )

        captured = "\n".join(messages)
        self.assertNotIn(token, captured)
        self.assertNotIn("/confirmations/", captured)

    def test_access_log_capture_would_detect_the_sentinel(self):
        # Control: prove the capture path is not vacuous.  This intentionally
        # enables Uvicorn's access log and expects the path/token to appear.
        token = self._pending_update("b.txt")
        messages = self._request_confirmation(token, access_log=True)

        captured = "\n".join(messages)
        self.assertIn(token, captured)
        self.assertIn("/confirmations/", captured)


if __name__ == "__main__":
    unittest.main()
