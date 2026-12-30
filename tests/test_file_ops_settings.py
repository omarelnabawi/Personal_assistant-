"""Session settings tests — Phase 9 T073 (FR-034/FR-035, SC-017/SC-018).

Covers: defaults ``allow_create=true``/``allow_delete=true``; reset to
defaults on ``core.new_conversation()`` and ``POST /new_chat``; reset on
process restart (fresh service construction); no settings file, database
row, cookie, ``localStorage``, or ``sessionStorage`` entry created;
settings traffic leaves the workspace and ``src/data/`` byte-identical;
two conversations cannot observe each other's settings.

FR-035's server-side *rejection* of disabled operations is enforced and
tested by Sub-phase 3 (T079/T080); here FR-035 is covered by the settings
being backend-owned state with no browser-storage representation.
"""

from __future__ import annotations

import hashlib
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from fastapi.testclient import TestClient  # noqa: E402

import core  # noqa: E402
import file_ops  # noqa: E402
import server  # noqa: E402
from file_ops.service import FileOperationsService  # noqa: E402
from file_ops.settings import FileOperationSettings  # noqa: E402
from tests.test_file_ops_support import temporary_service  # noqa: E402


def _tree_digest(root: Path) -> dict[str, str]:
    """sha256 of every file under ``root`` (content byte-identity)."""

    digest: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            digest[str(path.relative_to(root))] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
    return digest


def _tree_stat(root: Path) -> dict[str, tuple[int, int]]:
    """(size, mtime_ns) of every file under ``root`` — metadata identity
    without reading protected file contents."""

    snapshot: dict[str, tuple[int, int]] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            st = path.stat()
            snapshot[str(path.relative_to(root))] = (st.st_size, st.st_mtime_ns)
    return snapshot


class FileOperationSettingsTests(unittest.TestCase):
    """Unit tests for the memory-only settings object (T074)."""

    def test_defaults_are_allow_create_and_allow_delete(self):
        settings = FileOperationSettings()
        self.assertIs(settings.allow_create, True)
        self.assertIs(settings.allow_delete, True)
        # The package export exists and is the same class.
        self.assertIs(file_ops.FileOperationSettings, FileOperationSettings)

    def test_setters_change_flags_and_reset_restores_defaults(self):
        settings = FileOperationSettings()
        settings.set_allow_create(False)
        settings.set_allow_delete(False)
        self.assertIs(settings.allow_create, False)
        self.assertIs(settings.allow_delete, False)
        settings.reset()
        self.assertIs(settings.allow_create, True)
        self.assertIs(settings.allow_delete, True)

    def test_concurrent_access_is_thread_safe(self):
        settings = FileOperationSettings()
        errors: list[BaseException] = []

        def worker(index: int) -> None:
            try:
                for i in range(300):
                    settings.set_allow_create((index + i) % 2 == 0)
                    settings.set_allow_delete((index + i) % 3 == 0)
                    _ = settings.allow_create, settings.allow_delete
            except BaseException as exc:  # pragma: no cover - failure path
                errors.append(exc)

        threads = [
            threading.Thread(target=worker, args=(n,)) for n in range(4)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        settings.reset()
        self.assertIs(settings.allow_create, True)
        self.assertIs(settings.allow_delete, True)

    def test_exposes_no_serialization_or_persistence_hooks(self):
        # FR-034: the public surface is exactly the permission API — there
        # is no save/load/serialize/store path to a file, database, cookie,
        # localStorage, or sessionStorage anywhere on the object.
        settings = FileOperationSettings()
        public = {name for name in dir(settings) if not name.startswith("_")}
        self.assertEqual(
            public,
            {
                "allow_create",
                "allow_delete",
                "set_allow_create",
                "set_allow_delete",
                "reset",
            },
        )
        forbidden = (
            "save", "load", "store", "persist", "serial", "dump", "json",
            "pickle", "sqlite", "database", "cookie", "localstorage",
            "sessionstorage", "write", "to_",
        )
        for name in public:
            lowered = name.lower()
            self.assertFalse(
                any(token in lowered for token in forbidden),
                f"unexpected persistence-like hook: {name}",
            )


class SessionScopedSettingsTests(unittest.TestCase):
    """Service-level scoping, restart, rotation, and artifact-freedom."""

    def test_fresh_service_construction_starts_at_defaults(self):
        # SC-018: a fresh service construction (process restart) always
        # begins with settings at defaults, even if a previous service had
        # disabled both permissions.
        with temporary_service() as (first, _root, _store, _sessions):
            first.file_settings.set_allow_create(False)
            first.file_settings.set_allow_delete(False)
            with temporary_service() as (second, _r2, _s2, _se2):
                self.assertIs(second.file_settings.allow_create, True)
                self.assertIs(second.file_settings.allow_delete, True)
                # The two services do not share settings state at all.
                self.assertIsNot(first.file_settings, second.file_settings)

    def test_fresh_process_singleton_starts_at_defaults(self):
        # Same guarantee on the production singleton path: dropping the
        # service (as a process restart would) reconstructs it at defaults.
        with temporary_service() as (service, _root, _store, _sessions):
            previous = file_ops.get_service()
            try:
                file_ops.set_service(service)
                file_ops.get_service().file_settings.set_allow_create(False)
                file_ops.set_service(None)  # simulate process restart
                fresh = file_ops.get_service()
                self.assertIs(fresh.file_settings.allow_create, True)
                self.assertIs(fresh.file_settings.allow_delete, True)
            finally:
                file_ops.set_service(previous)

    def test_reset_session_restores_defaults_and_rotates_epoch(self):
        with temporary_service() as (service, _root, _store, _sessions):
            before = service.sessions.current()
            service.file_settings.set_allow_create(False)
            service.file_settings.set_allow_delete(False)
            new_session = service.reset_session()
            self.assertNotEqual(before, new_session)
            self.assertIs(service.file_settings.allow_create, True)
            self.assertIs(service.file_settings.allow_delete, True)

    def test_two_conversations_cannot_observe_each_others_settings(self):
        with temporary_service() as (first, _root, _store, _sessions):
            first.file_settings.set_allow_create(False)
            first.file_settings.set_allow_delete(False)
            # A different conversation (separate service/session state)
            # starts at defaults and cannot see the first conversation's
            # disabled values.
            with temporary_service() as (second, _r2, _s2, _se2):
                self.assertIs(second.file_settings.allow_create, True)
                self.assertIs(second.file_settings.allow_delete, True)
                second.file_settings.set_allow_delete(False)
            # And after New Chat the first conversation returns to defaults:
            # the previous conversation's values are not carried over.
            first.reset_session()
            self.assertIs(first.file_settings.allow_create, True)
            self.assertIs(first.file_settings.allow_delete, True)

    def test_settings_traffic_leaves_workspace_and_src_data_byte_identical(self):
        src_data = ROOT / "src" / "data"
        with temporary_service() as (service, root, _store, _sessions):
            # Baseline content so the workspace digest is non-trivial.
            service.create("notes/baseline.md", "baseline\n")
            workspace_before = _tree_digest(root)
            data_before = _tree_stat(src_data)

            # "Settings traffic": read, write, and reset the permission
            # flags and rotate the conversation — none of it may touch the
            # filesystem or create any settings artifact.
            service.file_settings.set_allow_create(False)
            service.file_settings.set_allow_delete(False)
            _ = (service.file_settings.allow_create,
                 service.file_settings.allow_delete)
            service.file_settings.reset()
            service.file_settings.set_allow_delete(False)
            service.reset_session()

            workspace_after = _tree_digest(root)
            data_after = _tree_stat(src_data)

        self.assertEqual(workspace_before, workspace_after)
        self.assertEqual(data_before, data_after)
        # No settings file appears in either tree.
        self.assertFalse(
            any("setting" in name.lower() for name in workspace_after)
        )
        self.assertFalse(any("setting" in name.lower() for name in data_after))

    def test_no_browser_storage_entry_for_settings(self):
        # FR-034: settings never reach cookies, localStorage, or
        # sessionStorage.  (sessionStorage.removeItem exists only to purge
        # the legacy confirmation-token key — never to store settings.)
        web = ROOT / "src" / "web"
        for path in ["js/assistant.js", "index.html"]:
            source = (web / path).read_text(encoding="utf-8")
            with self.subTest(path=path):
                self.assertNotIn("localStorage", source)
                self.assertNotIn("document.cookie", source)
                self.assertNotIn("sessionStorage.setItem", source)


class ConversationResetIntegrationTests(unittest.TestCase):
    """SC-017: ``core.new_conversation()`` and ``POST /new_chat`` reset
    settings to defaults alongside epoch rotation and pending clear."""

    def setUp(self):
        self._context = temporary_service()
        self.service, self.root, self.store, self.sessions = (
            self._context.__enter__()
        )
        self._previous_service = file_ops.get_service()
        file_ops.set_service(self.service)
        self._original_state = dict(core.state)
        self._original_folder = core.folder_path
        core.folder_path = Path("/tmp/opencode/fake_current_folder_sp1")
        self._patches = [
            mock.patch.object(core, "_ensure_initialized", lambda: None),
            mock.patch.object(
                core,
                "finish_conversation",
                return_value={"conversation_count": 0, "personal_info": {}},
            ),
            mock.patch.object(
                core,
                "_make_sound_folder",
                return_value=Path("/tmp/opencode/fake_folder_sp1"),
            ),
        ]
        for patcher in self._patches:
            patcher.start()
        self.client = TestClient(server.app)

    def tearDown(self):
        for patcher in reversed(self._patches):
            patcher.stop()
        core.state.clear()
        core.state.update(self._original_state)
        core.folder_path = self._original_folder
        file_ops.set_service(self._previous_service)
        self._context.__exit__(None, None, None)

    def _disable_both(self) -> None:
        self.service.file_settings.set_allow_create(False)
        self.service.file_settings.set_allow_delete(False)

    def test_core_new_conversation_resets_settings_to_defaults(self):
        self._disable_both()
        before_session = self.service.sessions.current()
        core.new_conversation()
        self.assertNotEqual(before_session, self.service.sessions.current())
        self.assertIs(self.service.file_settings.allow_create, True)
        self.assertIs(self.service.file_settings.allow_delete, True)

    def test_post_new_chat_resets_settings_to_defaults(self):
        self._disable_both()
        before_session = self.service.sessions.current()
        response = self.client.post("/new_chat")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        # Settings traffic must not set a cookie (FR-034).
        self.assertNotIn("set-cookie", response.headers)
        self.assertNotEqual(before_session, self.service.sessions.current())
        self.assertIs(self.service.file_settings.allow_create, True)
        self.assertIs(self.service.file_settings.allow_delete, True)


if __name__ == "__main__":
    unittest.main()
