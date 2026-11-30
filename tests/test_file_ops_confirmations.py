"""Confirmation-store tests (FR-015/018/019/020/031)."""

from __future__ import annotations

import hashlib
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.test_file_ops_support import FakeClock, temporary_service  # noqa: E402
from file_ops.confirmations import TTL_SECONDS  # noqa: E402
from file_ops.errors import ErrorCode, ToolError  # noqa: E402


class ConfirmationStoreTests(unittest.TestCase):
    def _request(self, service, path="a.txt", content="new"):
        service.create(path, "old")
        service.update_request(path, content)
        return service.take_pending_views()[0]

    def test_token_is_not_stored_in_plaintext(self):
        with temporary_service() as (service, _root, store, _sessions):
            view = self._request(service)
            self.assertNotIn(view.confirmation_id, store._actions)
            self.assertIn(
                __import__("hashlib").sha256(view.confirmation_id.encode()).hexdigest(),
                store._actions,
            )

    def test_single_use_and_prior_outcome(self):
        with temporary_service() as (service, _root, _store, _sessions):
            view = self._request(service)
            first = service.confirm(view.confirmation_id, path="a.txt", operation="update")
            self.assertTrue(first["ok"])
            second = service.confirm(view.confirmation_id, path="a.txt", operation="update")
            self.assertEqual(second["error"]["code"], "confirmation_already_used")
            self.assertEqual(second["error"]["details"]["prior_result"]["status"], "succeeded")

    def test_expiry_with_injected_clock(self):
        clock = FakeClock()
        with temporary_service(clock=clock) as (service, _root, _store, _sessions):
            view = self._request(service)
            clock.advance(TTL_SECONDS + 1)
            result = service.confirm(view.confirmation_id)
            self.assertEqual(result["error"]["code"], "confirmation_expired")
            self.assertEqual(service.read("a.txt")["content"], "old")

    def test_cancel_is_terminal_and_does_not_change_file(self):
        with temporary_service() as (service, root, _store, _sessions):
            view = self._request(service)
            result = service.cancel(view.confirmation_id)
            self.assertTrue(result["ok"])
            self.assertEqual((root / "a.txt").read_text(encoding="utf-8"), "old")
            again = service.confirm(view.confirmation_id)
            self.assertEqual(again["error"]["code"], "confirmation_already_used")

    def test_assertions_do_not_consume_on_mismatch(self):
        with temporary_service() as (service, root, _store, _sessions):
            view = self._request(service)
            wrong = service.confirm(view.confirmation_id, path="other.txt")
            self.assertEqual(wrong["error"]["code"], "confirmation_invalid")
            self.assertEqual(wrong["error"]["details"]["reason"], "path_mismatch")
            # The correct assertion still works, proving the action was not consumed.
            good = service.confirm(
                view.confirmation_id,
                path="a.txt",
                operation="update",
                preview_digest=view.preview_digest,
            )
            self.assertTrue(good["ok"])
            self.assertEqual((root / "a.txt").read_text(encoding="utf-8"), "new")

    def test_preview_digest_mismatch_does_not_consume(self):
        with temporary_service() as (service, _root, _store, _sessions):
            view = self._request(service)
            wrong = service.confirm(view.confirmation_id, preview_digest="0" * 64)
            self.assertEqual(wrong["error"]["details"]["reason"], "preview_mismatch")
            good = service.confirm(view.confirmation_id, preview_digest=view.preview_digest)
            self.assertTrue(good["ok"])

    def test_new_request_supersedes_old_one(self):
        with temporary_service() as (service, _root, _store, _sessions):
            first = self._request(service, content="newer")
            second = self._request(service, content="newest")
            result = service.confirm(first.confirmation_id)
            self.assertEqual(result["error"]["code"], "confirmation_invalid")
            self.assertEqual(result["error"]["details"]["reason"], "superseded")
            result = service.confirm(second.confirmation_id)
            self.assertTrue(result["ok"])

    def test_session_rotation_invalidates_pending_token(self):
        with temporary_service() as (service, _root, _store, sessions):
            view = self._request(service)
            sessions.rotate()
            result = service.confirm(view.confirmation_id)
            self.assertEqual(result["error"]["code"], "confirmation_invalid")
            self.assertEqual(result["error"]["details"]["reason"], "session_mismatch")

    def test_wrong_session_rejected(self):
        with temporary_service() as (service, _root, store, sessions):
            view = self._request(service)
            with self.assertRaises(ToolError) as caught:
                store.claim(view.confirmation_id, "another-session")
            self.assertEqual(caught.exception.code, ErrorCode.CONFIRMATION_INVALID)

    def test_concurrent_claim_has_one_winner(self):
        import threading

        with temporary_service() as (service, _root, store, sessions):
            view = self._request(service)
            outcomes = []

            def worker():
                try:
                    store.claim(view.confirmation_id, sessions.current())
                    outcomes.append("won")
                except ToolError as exc:
                    outcomes.append(exc.code.value)

            threads = [threading.Thread(target=worker) for _ in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(outcomes.count("won"), 1)
            self.assertEqual(len(outcomes), 8)

    def test_delete_action_has_no_preview(self):
        with temporary_service() as (service, _root, _store, _sessions):
            service.create("a.txt", "x")
            service.delete_request("a.txt")
            view = service.take_pending_views()[0]
            data = view.as_dict()
            self.assertNotIn("preview", data)
            self.assertNotIn("preview_digest", data)
            self.assertNotIn("new_size_bytes", data)
            self.assertEqual(data["replace_entire_file"], False)


class CreateStoreTests(unittest.TestCase):
    """Phase 9 T076: store-level create pending-action shape and bindings."""

    def _create(self, service, path="notes/new.md", content="fresh\n"):
        service.create_request(path, content)
        return service.take_pending_views()[0]

    def test_create_action_has_no_target_and_create_warning(self):
        with temporary_service() as (service, _root, store, sessions):
            view = self._create(service)
            action = store.get(view.confirmation_id, sessions.current())
            self.assertIsNone(action.target)
            self.assertEqual(action.operation, "create")
            self.assertEqual(
                view.warning,
                "A new file will be created with exactly the content shown in the preview. "
                "Nothing exists yet.",
            )
            data = view.as_dict()
            # No target exists, so the target fields are omitted entirely.
            self.assertNotIn("target_size_bytes", data)
            self.assertNotIn("target_sha256_prefix", data)
            self.assertIs(data["replace_entire_file"], False)
            self.assertEqual(data["operation"], "create")
            self.assertIn("preview", data)
            self.assertEqual(data["preview"]["kind"], "create")
            self.assertEqual(data["preview"]["text"], "fresh\n")
            self.assertIs(data["preview"]["truncated"], False)

    def test_create_token_is_not_stored_in_plaintext(self):
        with temporary_service() as (service, _root, store, _sessions):
            view = self._create(service)
            self.assertNotIn(view.confirmation_id, store._actions)
            self.assertIn(
                hashlib.sha256(view.confirmation_id.encode("utf-8")).hexdigest(),
                store._actions,
            )

    def test_create_request_supersedes_previous_create_for_same_path(self):
        with temporary_service() as (service, _root, store, sessions):
            first = self._create(service, content="one\n")
            second = self._create(service, content="two\n")
            with self.assertRaises(ToolError) as caught:
                store.claim(first.confirmation_id, sessions.current())
            self.assertEqual(caught.exception.code, ErrorCode.CONFIRMATION_INVALID)
            claimed = store.claim(second.confirmation_id, sessions.current())
            self.assertEqual(claimed.operation, "create")
            self.assertEqual(claimed.path, "notes/new.md")

    def test_create_wrong_session_rejected(self):
        with temporary_service() as (service, _root, store, _sessions):
            view = self._create(service)
            with self.assertRaises(ToolError) as caught:
                store.claim(view.confirmation_id, "another-session")
            self.assertEqual(caught.exception.code, ErrorCode.CONFIRMATION_INVALID)

    def test_create_expiry_with_injected_clock(self):
        clock = FakeClock()
        with temporary_service(clock=clock) as (service, root, _store, _sessions):
            view = self._create(service)
            clock.advance(TTL_SECONDS + 1)
            result = service.confirm(view.confirmation_id)
            self.assertEqual(result["error"]["code"], "confirmation_expired")
            self.assertFalse((root / "notes").exists())


if __name__ == "__main__":
    unittest.main()
