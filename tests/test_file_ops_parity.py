"""T062: CLI and HTTP confirmations share the same backend behavior."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(SRC))

from fastapi.testclient import TestClient  # noqa: E402

import app  # noqa: E402
import core  # noqa: E402
import file_ops  # noqa: E402
import server  # noqa: E402
from tests.test_file_ops_support import temporary_service  # noqa: E402


class ConfirmationParityTests(unittest.TestCase):
    def setUp(self):
        self._context = temporary_service()
        self.service, self.root, _store, _sessions = self._context.__enter__()
        self._previous_service = file_ops.get_service()
        file_ops.set_service(self.service)
        self._ensure_patch = mock.patch.object(core, "_ensure_initialized", lambda: None)
        self._ensure_patch.start()
        self.client = TestClient(server.app)

    def tearDown(self):
        self._ensure_patch.stop()
        file_ops.set_service(self._previous_service)
        self._context.__exit__(None, None, None)

    def _pending_update(self, path: str):
        self.service.create(path, "old")
        self.service.update_request(path, "new")
        return self.service.take_pending_views()[0]

    def _cli_decision(self, action: dict, answer: str) -> dict:
        captured: dict = {}
        real_confirm = core.confirm_action

        def record(*args, **kwargs):
            result = real_confirm(*args, **kwargs)
            captured["result"] = result
            return result

        with mock.patch("builtins.input", return_value=answer), mock.patch(
            "builtins.print"
        ), mock.patch.object(app.core, "confirm_action", side_effect=record):
            app._handle_pending_actions([action])
        return captured["result"]

    def _http_confirm(self, view):
        return self.client.post(
            f"/confirmations/{view.confirmation_id}/confirm",
            json={
                "path": view.path,
                "operation": view.operation,
                "preview_digest": view.preview_digest,
            },
        )

    def test_cli_and_http_confirmations_produce_the_same_success_shape(self):
        cli_view = self._pending_update("cli.txt")
        cli_result = self._cli_decision(cli_view.as_dict(), "confirm")

        http_view = self._pending_update("http.txt")
        http_response = self._http_confirm(http_view)
        self.assertEqual(http_response.status_code, 200)
        http_result = http_response.json()

        self.assertTrue(cli_result["ok"])
        self.assertTrue(http_result["ok"])
        self.assertEqual(cli_result["operation"], "update")
        self.assertEqual(http_result["operation"], "update")
        self.assertEqual(cli_result["status"], http_result["status"])
        for key in ("read_back", "bytes_match", "inode_stable"):
            self.assertEqual(
                cli_result["verification"][key],
                http_result["verification"][key],
            )
        self.assertEqual((self.root / "cli.txt").read_text(encoding="utf-8"), "new")
        self.assertEqual((self.root / "http.txt").read_text(encoding="utf-8"), "new")

    def test_cli_and_http_reject_a_second_confirmation_without_changing_the_file(self):
        cli_view = self._pending_update("cli.txt")
        self._cli_decision(cli_view.as_dict(), "confirm")
        cli_repeat = self._cli_decision(cli_view.as_dict(), "confirm")

        http_view = self._pending_update("http.txt")
        self._http_confirm(http_view)
        http_repeat = self.client.post(
            f"/confirmations/{http_view.confirmation_id}/confirm", json={}
        )

        self.assertEqual(cli_repeat["error"]["code"], "confirmation_already_used")
        self.assertEqual(http_repeat.status_code, 409)
        self.assertEqual(
            http_repeat.json()["error"]["code"], "confirmation_already_used"
        )
        self.assertEqual((self.root / "cli.txt").read_text(encoding="utf-8"), "new")
        self.assertEqual((self.root / "http.txt").read_text(encoding="utf-8"), "new")

    def test_cli_ambiguous_input_and_http_cancel_both_leave_the_file_unchanged(self):
        cli_view = self._pending_update("cli.txt")
        cli_result = self._cli_decision(cli_view.as_dict(), "yes")

        http_view = self._pending_update("http.txt")
        http_response = self.client.post(
            f"/confirmations/{http_view.confirmation_id}/cancel", json={}
        )
        self.assertEqual(http_response.status_code, 200)
        http_result = http_response.json()

        self.assertEqual(cli_result["status"], "cancelled")
        self.assertEqual(http_result["status"], "cancelled")
        self.assertEqual((self.root / "cli.txt").read_text(encoding="utf-8"), "old")
        self.assertEqual((self.root / "http.txt").read_text(encoding="utf-8"), "old")


if __name__ == "__main__":
    unittest.main()
