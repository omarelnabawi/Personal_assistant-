"""HTTP confirmation API and multi-worker startup tests (US3)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from fastapi.testclient import TestClient  # noqa: E402
from tests.test_file_ops_support import FakeClock, temporary_service  # noqa: E402
import core  # noqa: E402
import file_ops  # noqa: E402
import server  # noqa: E402
from helper.concurrency import detect_unsupported_worker_config  # noqa: E402


class HttpConfirmationTests(unittest.TestCase):
    def setUp(self):
        self._context = temporary_service()
        self.service, self.root, self.store, self.sessions = self._context.__enter__()
        self._previous_service = file_ops.get_service()
        file_ops.set_service(self.service)
        self._ensure_patch = mock.patch.object(core, "_ensure_initialized", lambda: None)
        self._ensure_patch.start()
        self.client = TestClient(server.app)

    def tearDown(self):
        self._ensure_patch.stop()
        file_ops.set_service(self._previous_service)
        self._context.__exit__(None, None, None)

    def _pending_update(self, path="a.txt", old="old", new="new"):
        self.service.create(path, old)
        self.service.update_request(path, new)
        return self.service.take_pending_views()[0]

    def test_get_returns_token_scoped_preview_and_no_store(self):
        view = self._pending_update()
        response = self.client.get(f"/confirmations/{view.confirmation_id}")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["path"], "a.txt")
        self.assertEqual(data["preview"]["text"], view.preview["text"])
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertIn("application/json", response.headers["content-type"])

    def test_unknown_and_wrong_assertion_statuses(self):
        view = self._pending_update()
        unknown = self.client.get("/confirmations/not-a-token")
        self.assertEqual(unknown.status_code, 404)
        self.assertEqual(unknown.json()["detail"]["error"]["code"], "confirmation_invalid")
        wrong = self.client.post(
            f"/confirmations/{view.confirmation_id}/confirm",
            json={"path": "other.txt"},
        )
        self.assertEqual(wrong.status_code, 409)
        self.assertEqual(wrong.json()["error"]["details"]["reason"], "path_mismatch")
        # Mismatch must not consume the action.
        good = self.client.post(
            f"/confirmations/{view.confirmation_id}/confirm",
            json={"path": "a.txt", "operation": "update", "preview_digest": view.preview_digest},
        )
        self.assertEqual(good.status_code, 200)
        self.assertTrue(good.json()["ok"])

    def test_confirm_and_reuse(self):
        view = self._pending_update()
        first = self.client.post(f"/confirmations/{view.confirmation_id}/confirm", json={})
        self.assertEqual(first.status_code, 200)
        second = self.client.post(f"/confirmations/{view.confirmation_id}/confirm", json={})
        self.assertEqual(second.status_code, 409)
        self.assertEqual(second.json()["error"]["code"], "confirmation_already_used")
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "new")

    def test_cancel_does_not_change_file(self):
        view = self._pending_update()
        response = self.client.post(f"/confirmations/{view.confirmation_id}/cancel", json={})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "cancelled")
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "old")

    def test_get_terminal_is_404(self):
        view = self._pending_update()
        self.client.post(f"/confirmations/{view.confirmation_id}/confirm", json={})
        response = self.client.get(f"/confirmations/{view.confirmation_id}")
        self.assertEqual(response.status_code, 404)

    def test_expired_get_and_confirm(self):
        clock = FakeClock()
        with temporary_service(clock=clock) as (service, root, _store, sessions):
            service.create("a.txt", "old")
            service.update_request("a.txt", "new")
            view = service.take_pending_views()[0]
            file_ops.set_service(service)
            clock.advance(301)
            expired_get = self.client.get(f"/confirmations/{view.confirmation_id}")
            self.assertEqual(expired_get.status_code, 404)
            self.assertEqual(expired_get.json()["detail"]["error"]["code"], "confirmation_expired")
            confirm = self.client.post(f"/confirmations/{view.confirmation_id}/confirm", json={})
            self.assertEqual(confirm.status_code, 409)
            self.assertEqual(confirm.json()["error"]["code"], "confirmation_expired")
            self.assertEqual((root / "a.txt").read_text(encoding="utf-8"), "old")

    def test_session_rotation_makes_token_invalid(self):
        view = self._pending_update()
        self.sessions.rotate()
        response = self.client.post(f"/confirmations/{view.confirmation_id}/confirm", json={})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["code"], "confirmation_invalid")
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "old")

    def test_chat_pending_actions_projection(self):
        view = self._pending_update()

        def fake_ask(_text):
            core._turn_local.pending = [view.as_dict()]
            return "confirmation needed"

        with mock.patch.object(server, "ask", side_effect=fake_ask):
            response = self.client.post("/chat", json={"message": "update a.txt"})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["reply"], "confirmation needed")
        self.assertEqual(len(body["pending_actions"]), 1)
        self.assertNotIn("preview", body["reply"])

    def test_delete_metadata_has_no_preview(self):
        self.service.create("a.txt", "x")
        self.service.delete_request("a.txt")
        view = self.service.take_pending_views()[0]
        response = self.client.get(f"/confirmations/{view.confirmation_id}")
        data = response.json()
        self.assertNotIn("preview", data)
        self.assertNotIn("preview_digest", data)
        self.assertFalse(data["replace_entire_file"])

    # ------------------------------------------------------------------
    # Phase 9 T079/T081: session settings over /chat (FR-034/FR-035)
    # ------------------------------------------------------------------
    def test_chat_settings_apply_before_agent_and_omitted_means_defaults(self):
        observed = {}

        def fake_ask(_text):
            # The flag must already be applied when the agent runs.
            observed["allow_create"] = self.service.file_settings.allow_create
            observed["allow_delete"] = self.service.file_settings.allow_delete
            return "ok"

        with mock.patch.object(server, "ask", side_effect=fake_ask):
            response = self.client.post(
                "/chat",
                json={"message": "hi", "settings": {"allow_create": False}},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reply"], "ok")
        self.assertIs(observed["allow_create"], False)
        # Partial settings object: unspecified key keeps its default (True).
        self.assertIs(observed["allow_delete"], True)
        blocked = self.service.create_request("notes/x.md", "x")
        self.assertEqual(blocked["error"]["code"], "operation_disabled")
        # Omitted settings field ⇒ contract defaults (http-confirmation-api §1):
        # the follow-up request restores both permissions.
        with mock.patch.object(server, "ask", return_value="ok"):
            reset = self.client.post("/chat", json={"message": "again"})
        self.assertEqual(reset.status_code, 200)
        self.assertTrue(self.service.file_settings.allow_create)
        self.assertTrue(self.service.file_settings.allow_delete)
        self.assertTrue(self.service.create_request("notes/x.md", "x")["ok"])

    def test_disabled_confirm_is_403_and_consumes_nothing(self):
        self.service.create_request("a.txt", "content")
        view = self.service.take_pending_views()[0]
        self.service.file_settings.set_allow_create(False)
        blocked = self.client.post(
            f"/confirmations/{view.confirmation_id}/confirm", json={}
        )
        self.assertEqual(blocked.status_code, 403)
        error = blocked.json()["error"]
        self.assertEqual(error["code"], "operation_disabled")
        # Content-free details: only the operation name.
        self.assertEqual(error["details"], {"operation": "create"})
        # Nothing consumed: still pending, no filesystem change.
        self.assertEqual(self.service.pending_count(), 1)
        self.assertFalse((self.root / "a.txt").exists())
        # Re-enabled in the same conversation: the same token now confirms.
        self.service.file_settings.set_allow_create(True)
        allowed = self.client.post(
            f"/confirmations/{view.confirmation_id}/confirm", json={}
        )
        self.assertEqual(allowed.status_code, 200)
        self.assertTrue(allowed.json()["ok"])
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "content")

    def test_confirm_accepts_create_in_operation_allowlist(self):
        # T081: "create" is a legal confirmation assertion (was a 400).
        self.service.create_request("a.txt", "content")
        view = self.service.take_pending_views()[0]
        response = self.client.post(
            f"/confirmations/{view.confirmation_id}/confirm",
            json={
                "path": "a.txt",
                "operation": "create",
                "preview_digest": view.preview_digest,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "content")


class WorkerDetectionTests(unittest.TestCase):
    def test_each_known_signal_fails_closed(self):
        cases = [
            ({"WEB_CONCURRENCY": "2"}, ["server"]),
            ({"UVICORN_WORKERS": "2"}, ["server"]),
            ({"GUNICORN_CMD_ARGS": "--workers 2"}, ["server"]),
            ({}, ["server", "--workers", "2"]),
            ({}, ["server", "--workers=2"]),
            ({}, ["server", "-w", "2"]),
        ]
        for env, argv in cases:
            with self.subTest(env=env, argv=argv):
                diagnostic = detect_unsupported_worker_config(env, argv)
                self.assertIsNotNone(diagnostic)
                self.assertIn("exactly one", diagnostic)
                self.assertIn("best-effort", diagnostic)
                self.assertIn("not exhaustive", diagnostic)

    def test_single_worker_signals_are_allowed(self):
        self.assertIsNone(
            detect_unsupported_worker_config(
                {"WEB_CONCURRENCY": "1", "UVICORN_WORKERS": "1"}, ["server"]
            )
        )
        self.assertIsNone(detect_unsupported_worker_config({}, ["server", "--workers", "1"]))


if __name__ == "__main__":
    unittest.main()
