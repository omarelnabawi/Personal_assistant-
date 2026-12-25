"""High-level service tests (US1/US4)."""

from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.test_file_ops_support import FakeClock, temporary_service  # noqa: E402
from file_ops.confirmations import TTL_SECONDS  # noqa: E402

# Exact contract strings (tool-contracts.md §3, data-model.md §8).
CREATE_MESSAGE = (
    "Creating a file requires explicit confirmation. A preview of the complete proposed content "
    "is available in the interface. Nothing has been created yet; do not claim the file was created."
)
CREATE_WARNING = (
    "A new file will be created with exactly the content shown in the preview. Nothing exists yet."
)


class ServiceTests(unittest.TestCase):
    def test_create_read_update_confirm(self):
        # T014 [Superseded 2026-11-21 (Q-07) — rewritten by T076/T089]: the
        # "normal create" flow is two-phase. create_request returns
        # confirmation_required and creates nothing — not even parent
        # folders — until confirm executes the verified write. The direct
        # create() primitive (immediate write) is the confirmed-execution
        # primitive used for setup and remains covered by the size/perf
        # tests below. The update flow is unchanged by Q-07.
        with temporary_service() as (service, root, _store, _sessions):
            requested = service.create_request("notes/todo.md", "one\n")
            self.assertEqual(requested["status"], "confirmation_required")
            self.assertFalse((root / "notes").exists())
            view = service.take_pending_views()[0]
            created = service.confirm(
                view.confirmation_id,
                path="notes/todo.md",
                operation="create",
                preview_digest=view.preview_digest,
            )
            self.assertTrue(created["ok"])
            self.assertTrue(created["verification"]["read_back"])
            read = service.read("notes/todo.md")
            self.assertEqual(read["content"], "one\n")
            requested = service.update_request("notes/todo.md", "two\n")
            self.assertEqual(requested["status"], "confirmation_required")
            self.assertNotIn("confirmation_id", requested)
            self.assertNotIn("preview", requested)
            view = service.take_pending_views()[0]
            result = service.confirm(
                view.confirmation_id,
                path="notes/todo.md",
                operation="update",
                preview_digest=view.preview_digest,
            )
            self.assertTrue(result["ok"])
            self.assertEqual((root / "notes/todo.md").read_text(encoding="utf-8"), "two\n")

    def test_update_missing_file_is_not_found(self):
        with temporary_service() as (service, _root, _store, _sessions):
            result = service.update_request("missing.txt", "x")
            self.assertEqual(result["error"]["code"], "not_found")
            self.assertFalse(service.take_pending_views())

    def test_delete_requires_confirmation(self):
        with temporary_service() as (service, root, _store, _sessions):
            service.create("old.txt", "x")
            requested = service.delete_request("old.txt")
            self.assertEqual(requested["status"], "confirmation_required")
            self.assertTrue((root / "old.txt").exists())
            view = service.take_pending_views()[0]
            self.assertTrue(service.confirm(view.confirmation_id).get("ok", True))
            self.assertFalse((root / "old.txt").exists())

    def test_stale_target_is_rejected(self):
        with temporary_service() as (service, root, _store, _sessions):
            service.create("a.txt", "old")
            service.update_request("a.txt", "new")
            view = service.take_pending_views()[0]
            (root / "a.txt").write_text("external", encoding="utf-8")
            result = service.confirm(view.confirmation_id)
            self.assertEqual(result["error"]["code"], "stale_target")
            self.assertEqual((root / "a.txt").read_text(encoding="utf-8"), "external")

    def test_structured_failures_have_no_content(self):
        with temporary_service() as (service, _root, _store, _sessions):
            result = service.read("../secret.txt")
            self.assertFalse(result["ok"])
            self.assertNotIn("secret content", str(result))
            self.assertIn("hint", result["error"])

    def test_whole_file_replacement_binds_preview(self):
        with temporary_service() as (service, _root, _store, _sessions):
            service.create("a.txt", "alpha\n")
            service.update_request("a.txt", "beta\n")
            view = service.take_pending_views()[0]
            self.assertIsNotNone(view.preview)
            self.assertTrue(view.preview["replace_entire_file"])
            self.assertEqual(view.preview["digest"], view.preview_digest)
            self.assertEqual(view.preview_digest, service.store.view(view.confirmation_id, service.store.get(view.confirmation_id, service.sessions.current())).preview_digest)

    def test_size_boundaries(self):
        with temporary_service() as (service, root, _store, _sessions):
            self.assertTrue(service.create("max.txt", "x" * 200_000)["ok"])
            self.assertEqual(service.create("over.txt", "x" * 200_001)["error"]["code"], "file_too_large")
            self.assertFalse((root / "over.txt").exists())

    def test_max_size_create_read_update_delete_within_two_seconds(self):
        import time

        with temporary_service() as (service, root, _store, _sessions):
            content = "x" * 200_000
            started = time.perf_counter()

            created = service.create("perf.txt", content)
            self.assertTrue(created["ok"])
            read = service.read("perf.txt")
            self.assertEqual(read["content"], content)
            self.assertTrue(service.update_request("perf.txt", "y" * 200_000)["ok"])
            update_view = service.take_pending_views()[0]
            self.assertTrue(service.confirm(update_view.confirmation_id)["ok"])
            self.assertTrue(service.delete_request("perf.txt")["ok"])
            delete_view = service.take_pending_views()[0]
            self.assertTrue(service.confirm(delete_view.confirmation_id)["ok"])

            elapsed = time.perf_counter() - started
            self.assertLess(elapsed, 2.0)
            self.assertFalse((root / "perf.txt").exists())
            self.assertEqual(list(root.glob(".tmp-*")), [])


class CreateLifecycleTests(unittest.TestCase):
    """Phase 9 T076: create → pending action → confirm/cancel lifecycle (Q-07/FR-012).

    These tests are the Phase 9 counterparts of the superseded create
    portions of T018 (nested parents, already-exists, five-minute binding)
    and T024 (read-back, byte size, inode stability, nested folders);
    their update-side coverage stays in ServiceTests as written.
    """

    def test_create_request_returns_confirmation_required_with_complete_preview(self):
        # T018 [create portion superseded 2026-11-21 (Q-07) — rewritten by
        # T076/T089]: nothing exists at request time, not even parents.
        # Deliberately bigger than the 16 KiB / 400-line update-preview caps:
        # a create preview must carry the complete proposed content.
        content = "\n".join(f"line-{i:04d} " + "abcdefghij" * 6 for i in range(500))
        encoded = content.encode("utf-8")
        self.assertGreater(len(encoded), 16 * 1024)
        self.assertGreater(len(content.splitlines()), 400)
        with temporary_service() as (service, root, _store, _sessions):
            result = service.create_request("notes/todo.md", content)
            self.assertTrue(result["ok"])
            self.assertEqual(result["status"], "confirmation_required")
            self.assertIs(result["confirmation_required"], True)
            self.assertEqual(result["message"], CREATE_MESSAGE)
            self.assertEqual(result["verification"], {"target_absent": True})
            # Exact contract envelope: nothing more, nothing less.
            self.assertEqual(
                set(result),
                {
                    "ok",
                    "operation",
                    "path",
                    "status",
                    "confirmation_required",
                    "message",
                    "verification",
                },
            )
            self.assertNotIn(content[:64], json.dumps(result, ensure_ascii=False))
            # No filesystem change at request time — not even parent folders.
            self.assertFalse((root / "notes").exists())

            view = service.take_pending_views()[0]
            self.assertEqual(view.operation, "create")
            self.assertEqual(view.warning, CREATE_WARNING)
            self.assertIsNone(view.target_size_bytes)
            self.assertIsNone(view.target_sha256_prefix)
            data = view.as_dict()
            # Create views omit the target fields: no target exists (Q-07).
            self.assertNotIn("target_size_bytes", data)
            self.assertNotIn("target_sha256_prefix", data)
            preview = data["preview"]
            self.assertEqual(preview["kind"], "create")
            self.assertEqual(preview["text"], content)  # complete, byte-for-byte
            self.assertIs(preview["truncated"], False)
            self.assertIs(preview["replace_entire_file"], False)
            self.assertEqual(preview["new_size_bytes"], len(encoded))
            self.assertEqual(preview["new_sha256"], hashlib.sha256(encoded).hexdigest())
            self.assertNotIn("context_lines", preview)
            self.assertNotIn("old_size_bytes", preview)
            self.assertNotIn("old_sha256", preview)
            self.assertEqual(len(preview["digest"]), 64)
            self.assertEqual(data["preview_digest"], preview["digest"])
            self.assertEqual(data["new_size_bytes"], len(encoded))
            self.assertIs(data["replace_entire_file"], False)

    def test_confirm_creates_exactly_one_file_with_parents_only_at_execution(self):
        # T018/T024 [create portions superseded 2026-11-21 (Q-07) — rewritten
        # by T076/T089]: nested parent creation, exact read-back, byte size,
        # and inode stability now assert at confirmed execution.
        with temporary_service() as (service, root, _store, _sessions):
            result = service.create_request("notes/deep/todo.md", "buy milk\n")
            self.assertTrue(result["ok"])
            # Request phase: no target and no parent folders.
            self.assertFalse((root / "notes").exists())
            view = service.take_pending_views()[0]
            outcome = service.confirm(
                view.confirmation_id,
                path="notes/deep/todo.md",
                operation="create",
                preview_digest=view.preview_digest,
            )
            self.assertTrue(outcome["ok"])
            self.assertEqual(outcome["status"], "succeeded")
            self.assertEqual(outcome["operation"], "create")
            self.assertEqual(outcome["size_bytes"], len(b"buy milk\n"))
            self.assertEqual(
                outcome["verification"],
                {"read_back": True, "bytes_match": True, "inode_stable": True},
            )
            # Exactly one file whose bytes equal the previewed content.
            target = root / "notes/deep/todo.md"
            self.assertTrue(target.is_file())
            self.assertEqual(target.read_bytes(), b"buy milk\n")
            files = [entry for entry in (root / "notes/deep").iterdir() if entry.is_file()]
            self.assertEqual(len(files), 1)
            # Parents were created only at confirmed execution.
            self.assertTrue((root / "notes").is_dir())
            self.assertTrue((root / "notes/deep").is_dir())
            self.assertEqual(list(root.glob(".tmp-*")), [])
            self.assertEqual(service.pending_count(), 0)

    def test_cancel_creates_nothing(self):
        with temporary_service() as (service, root, _store, _sessions):
            service.create_request("cancel-me/here.md", "nope\n")
            view = service.take_pending_views()[0]
            cancelled = service.cancel(view.confirmation_id)
            self.assertTrue(cancelled["ok"])
            self.assertEqual(cancelled["status"], "cancelled")
            self.assertFalse((root / "cancel-me").exists())
            self.assertEqual(service.pending_count(), 0)
            again = service.confirm(view.confirmation_id)
            self.assertEqual(again["error"]["code"], "confirmation_already_used")
            self.assertFalse((root / "cancel-me").exists())

    def test_confirmation_is_single_use(self):
        with temporary_service() as (service, root, _store, _sessions):
            service.create_request("once.txt", "exactly once\n")
            view = service.take_pending_views()[0]
            first = service.confirm(
                view.confirmation_id,
                path="once.txt",
                operation="create",
                preview_digest=view.preview_digest,
            )
            self.assertTrue(first["ok"])
            second = service.confirm(
                view.confirmation_id,
                path="once.txt",
                operation="create",
                preview_digest=view.preview_digest,
            )
            self.assertEqual(second["error"]["code"], "confirmation_already_used")
            # Exactly one file with the confirmed bytes; no second write.
            self.assertEqual((root / "once.txt").read_bytes(), b"exactly once\n")
            self.assertEqual(len([p for p in root.iterdir() if p.is_file()]), 1)

    def test_wrong_assertions_do_not_consume_pending(self):
        with temporary_service() as (service, root, _store, _sessions):
            service.create_request("notes/x.md", "final\n")
            view = service.take_pending_views()[0]
            token = view.confirmation_id
            wrong_path = service.confirm(token, path="other.md")
            self.assertEqual(wrong_path["error"]["code"], "confirmation_invalid")
            self.assertEqual(wrong_path["error"]["details"]["reason"], "path_mismatch")
            wrong_op = service.confirm(token, path="notes/x.md", operation="update")
            self.assertEqual(wrong_op["error"]["code"], "confirmation_invalid")
            self.assertEqual(wrong_op["error"]["details"]["reason"], "operation_mismatch")
            wrong_digest = service.confirm(
                token, path="notes/x.md", operation="create", preview_digest="0" * 64
            )
            self.assertEqual(wrong_digest["error"]["code"], "confirmation_invalid")
            self.assertEqual(wrong_digest["error"]["details"]["reason"], "preview_mismatch")
            # Invalid attempts consumed nothing: no file, no folders, still pending.
            self.assertFalse((root / "notes").exists())
            self.assertEqual(service.pending_count(), 1)
            good = service.confirm(
                token,
                path="notes/x.md",
                operation="create",
                preview_digest=view.preview_digest,
            )
            self.assertTrue(good["ok"])
            self.assertEqual((root / "notes/x.md").read_bytes(), b"final\n")

    def test_session_rotation_invalidates_pending(self):
        with temporary_service() as (service, root, _store, _sessions):
            service.create_request("rotate.md", "gone\n")
            view = service.take_pending_views()[0]
            service.reset_session()
            result = service.confirm(view.confirmation_id)
            self.assertEqual(result["error"]["code"], "confirmation_invalid")
            self.assertEqual(result["error"]["details"]["reason"], "session_mismatch")
            self.assertFalse((root / "rotate.md").exists())

    def test_expired_creates_nothing(self):
        # T018 [five-minute pending-action binding superseded 2026-11-21
        # (Q-07) — rewritten by T076/T089]: the bound token expires and a
        # late confirm creates nothing.
        clock = FakeClock()
        with temporary_service(clock=clock) as (service, root, _store, _sessions):
            service.create_request("late.md", "too late\n")
            view = service.take_pending_views()[0]
            clock.advance(TTL_SECONDS + 1)
            result = service.confirm(view.confirmation_id)
            self.assertEqual(result["error"]["code"], "confirmation_expired")
            self.assertFalse((root / "late.md").exists())
            self.assertEqual(service.pending_count(), 0)

    def test_already_exists_at_request_creates_no_pending(self):
        # T018 [already-exists behavior superseded 2026-11-21 (Q-07) —
        # rewritten by T076/T089]: an existing target fails the request and
        # opens no pending action.
        with temporary_service() as (service, root, _store, _sessions):
            service.create("a.txt", "original\n")
            result = service.create_request("a.txt", "replacement\n")
            self.assertEqual(result["error"]["code"], "already_exists")
            self.assertEqual(service.pending_count(), 0)
            self.assertFalse(service.take_pending_views())
            self.assertEqual((root / "a.txt").read_bytes(), b"original\n")

    def test_target_appears_between_request_and_confirm(self):
        with temporary_service() as (service, root, _store, _sessions):
            service.create_request("race.txt", "planned\n")
            view = service.take_pending_views()[0]
            # The target appears after the request (setup via the primitive).
            service.create("race.txt", "intruder\n")
            outcome = service.confirm(
                view.confirmation_id,
                path="race.txt",
                operation="create",
                preview_digest=view.preview_digest,
            )
            self.assertEqual(outcome["error"]["code"], "already_exists")
            # The existing file is untouched; the pending action is terminal.
            self.assertEqual((root / "race.txt").read_bytes(), b"intruder\n")
            self.assertEqual(service.pending_count(), 0)

    def test_envelope_and_view_do_not_leak_content_or_token(self):
        secret = "SECRET-PROPOSED-CONTENT-48291"
        with temporary_service() as (service, root, store, _sessions):
            result = service.create_request("secret-note.md", secret)
            # The model-visible envelope carries no token, preview, or content.
            dump = json.dumps(result, ensure_ascii=False)
            self.assertNotIn(secret, dump)
            self.assertNotIn("confirmation_id", result)
            self.assertNotIn("preview", result)
            view = service.take_pending_views()[0]
            data = view.as_dict()
            # The token exists only as the client-facing confirmation_id;
            # the store keeps it hashed, never in plaintext.
            self.assertNotIn(view.confirmation_id, store._actions)
            self.assertIn(
                hashlib.sha256(view.confirmation_id.encode("utf-8")).hexdigest(),
                store._actions,
            )
            # No raw proposed-content fields in the view — only the sanctioned
            # user-facing preview projection (data-model §9 / SC-014).
            self.assertNotIn("new_content", data)
            self.assertNotIn("proposed_bytes", data)
            self.assertNotIn("token_hash", data)
            self.assertEqual(data["preview"]["text"], secret)
            self.assertFalse((root / "secret-note.md").exists())

    def test_create_request_threads_turn_id_into_projection(self):
        with temporary_service() as (service, _root, _store, _sessions):
            turn_id = service.begin_turn()
            result = service.create_request("notes/turn.md", "hi\n", turn_id=turn_id)
            self.assertTrue(result["ok"])
            # A later turn becomes active and is empty: the view must stay
            # addressable through its own turn id (LangGraph worker threads).
            other = service.begin_turn()
            self.assertNotEqual(other, turn_id)
            self.assertFalse(service.take_pending_views())
            views = service.take_pending_views(turn_id=turn_id)
            self.assertEqual(len(views), 1)
            self.assertEqual(views[0].path, "notes/turn.md")
            self.assertEqual(views[0].operation, "create")

    def test_create_request_supersedes_previous_pending_for_same_path(self):
        with temporary_service() as (service, root, _store, _sessions):
            service.create_request("notes/super.md", "version one\n")
            first = service.take_pending_views()[0]
            service.create_request("notes/super.md", "version two\n")
            second = service.take_pending_views()[0]
            self.assertNotEqual(first.confirmation_id, second.confirmation_id)
            stale = service.confirm(
                first.confirmation_id,
                path="notes/super.md",
                operation="create",
                preview_digest=first.preview_digest,
            )
            self.assertEqual(stale["error"]["code"], "confirmation_invalid")
            self.assertEqual(stale["error"]["details"]["reason"], "superseded")
            self.assertFalse((root / "notes").exists())
            winner = service.confirm(
                second.confirmation_id,
                path="notes/super.md",
                operation="create",
                preview_digest=second.preview_digest,
            )
            self.assertTrue(winner["ok"])
            self.assertEqual((root / "notes/super.md").read_bytes(), b"version two\n")

    def test_concurrent_confirms_have_exactly_one_winner(self):
        import threading

        with temporary_service() as (service, root, _store, _sessions):
            content = "concurrent\n"
            service.create_request("notes/concurrent.md", content)
            view = service.take_pending_views()[0]
            outcomes = []
            lock = threading.Lock()

            def worker():
                result = service.confirm(
                    view.confirmation_id,
                    path="notes/concurrent.md",
                    operation="create",
                    preview_digest=view.preview_digest,
                )
                with lock:
                    outcomes.append(result)

            threads = [threading.Thread(target=worker) for _ in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()

            self.assertEqual(len(outcomes), 8)
            winners = [r for r in outcomes if r.get("ok")]
            self.assertEqual(len(winners), 1)
            losers = [r for r in outcomes if not r.get("ok")]
            self.assertEqual(
                {r["error"]["code"] for r in losers}, {"confirmation_already_used"}
            )
            # Exactly one file with the previewed bytes.
            files = [p for p in (root / "notes").iterdir() if p.is_file()]
            self.assertEqual(len(files), 1)
            self.assertEqual(files[0].read_bytes(), content.encode("utf-8"))
            self.assertEqual(list(root.glob(".tmp-*")), [])


class SettingsEnforcementTests(unittest.TestCase):
    """Phase 9 T079/T080: session-settings enforcement (FR-034/FR-035, SC-016).

    The gates run before any path normalization or filesystem access, and a
    disabled confirmation consumes nothing — the pending action stays
    confirmable after the setting is re-enabled within the conversation.
    """

    def test_disabled_create_rejected_before_path_or_fs_work(self):
        with temporary_service() as (service, root, _store, _sessions):
            service.file_settings.set_allow_create(False)
            # Even an invalid path must yield operation_disabled: the gate
            # precedes path/FS work (contracts/errors.md §3 mapping rule).
            blocked = service.create_request("../escape.txt", "x")
            self.assertFalse(blocked["ok"])
            self.assertEqual(blocked["error"]["code"], "operation_disabled")
            # Content-free details rule: only the operation, never content.
            self.assertEqual(blocked["error"]["details"], {"operation": "create"})
            # The direct primitive is gated identically.
            primitive = service.create("notes/new.md", "x")
            self.assertEqual(primitive["error"]["code"], "operation_disabled")
            self.assertEqual(primitive["error"]["details"], {"operation": "create"})
            # No filesystem change at all: no files, no parent folders.
            self.assertEqual(list(root.iterdir()), [])
            self.assertEqual(service.pending_count(), 0)
            self.assertFalse(service.take_pending_views())

    def test_disabled_delete_rejected_before_pending_action(self):
        with temporary_service() as (service, root, _store, _sessions):
            service.create("a.txt", "keep")
            service.file_settings.set_allow_delete(False)
            blocked = service.delete_request("a.txt")
            self.assertFalse(blocked["ok"])
            self.assertEqual(blocked["error"]["code"], "operation_disabled")
            self.assertEqual(blocked["error"]["details"], {"operation": "delete"})
            # Nothing pending, file untouched.
            self.assertEqual(service.pending_count(), 0)
            self.assertFalse(service.take_pending_views())
            self.assertEqual((root / "a.txt").read_text(encoding="utf-8"), "keep")

    def test_read_and_update_unaffected_when_both_disabled(self):
        # FR-035: no toggle may affect read or update.
        with temporary_service() as (service, root, _store, _sessions):
            service.create("a.txt", "old")
            service.file_settings.set_allow_create(False)
            service.file_settings.set_allow_delete(False)
            read = service.read("a.txt")
            self.assertTrue(read["ok"])
            self.assertEqual(read["content"], "old")
            requested = service.update_request("a.txt", "new")
            self.assertEqual(requested["status"], "confirmation_required")
            view = service.take_pending_views()[0]
            confirmed = service.confirm(
                view.confirmation_id,
                path="a.txt",
                operation="update",
                preview_digest=view.preview_digest,
            )
            self.assertTrue(confirmed["ok"])
            self.assertEqual((root / "a.txt").read_text(encoding="utf-8"), "new")

    def test_disabled_create_confirm_consumes_nothing_until_reenabled(self):
        with temporary_service() as (service, root, _store, _sessions):
            # Requested while the setting was still enabled.
            service.create_request("notes/todo.md", "plan\n")
            view = service.take_pending_views()[0]
            # Disabled before confirming: rejected, and the token still works.
            service.file_settings.set_allow_create(False)
            blocked = service.confirm(
                view.confirmation_id,
                path="notes/todo.md",
                operation="create",
                preview_digest=view.preview_digest,
            )
            self.assertEqual(blocked["error"]["code"], "operation_disabled")
            self.assertEqual(blocked["error"]["details"], {"operation": "create"})
            self.assertEqual(service.pending_count(), 1)  # nothing consumed
            self.assertFalse((root / "notes").exists())  # no FS change
            # Re-enabling within the same conversation lets it through.
            service.file_settings.set_allow_create(True)
            allowed = service.confirm(
                view.confirmation_id,
                path="notes/todo.md",
                operation="create",
                preview_digest=view.preview_digest,
            )
            self.assertTrue(allowed["ok"])
            self.assertEqual((root / "notes/todo.md").read_bytes(), b"plan\n")
            self.assertEqual(service.pending_count(), 0)

    def test_disabled_delete_confirm_consumes_nothing_until_reenabled(self):
        with temporary_service() as (service, root, _store, _sessions):
            service.create("a.txt", "keep")
            service.delete_request("a.txt")
            view = service.take_pending_views()[0]
            service.file_settings.set_allow_delete(False)
            blocked = service.confirm(view.confirmation_id)
            self.assertEqual(blocked["error"]["code"], "operation_disabled")
            self.assertEqual(blocked["error"]["details"], {"operation": "delete"})
            self.assertEqual(service.pending_count(), 1)
            self.assertEqual((root / "a.txt").read_text(encoding="utf-8"), "keep")
            service.file_settings.set_allow_delete(True)
            self.assertTrue(service.confirm(view.confirmation_id)["ok"])
            self.assertFalse((root / "a.txt").exists())


if __name__ == "__main__":
    unittest.main()
