"""Focused filesystem failure-injection tests (T056)."""

from __future__ import annotations

import errno
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.test_file_ops_support import temporary_service  # noqa: E402
from file_ops import fs  # noqa: E402
from file_ops.confirmations import ConfirmationStore  # noqa: E402
from file_ops.service import FileOperationsService  # noqa: E402
from file_ops.session import ConversationSessions  # noqa: E402
from file_ops.workspace import ManagedWorkspace  # noqa: E402


class FailingDirSyncWorkspace(ManagedWorkspace):
    """Fail the first directory fsync, then allow guarded cleanup to sync."""

    def __init__(self, root):
        super().__init__(root)
        self.fail_next_dir_sync = True

    def _fsync_dir(self, fd):
        if self.fail_next_dir_sync:
            self.fail_next_dir_sync = False
            raise OSError(errno.EIO, "injected directory fsync failure")
        return super()._fsync_dir(fd)


class WorkspaceFailureInjectionTests(unittest.TestCase):
    def _service_for(self, workspace):
        service = FileOperationsService(
            workspace=workspace,
            store=ConfirmationStore(),
            sessions=ConversationSessions(),
        )
        service.ensure_workspace()
        return service

    def test_short_writes_are_retried(self):
        with temporary_service() as (service, root, _store, _sessions):
            real_write = os.write
            calls = []

            def short_write(fd, data):
                calls.append(len(data))
                return real_write(fd, data[:1])

            with mock.patch("os.write", side_effect=short_write):
                result = service.create("short.txt", "abcdef")

            self.assertTrue(result["ok"])
            self.assertEqual((root / "short.txt").read_text(encoding="utf-8"), "abcdef")
            self.assertGreater(len(calls), 1)

    def test_no_space_failure_leaves_no_target_or_temp_file(self):
        with temporary_service() as (service, root, _store, _sessions):
            with mock.patch(
                "os.write",
                side_effect=OSError(errno.ENOSPC, "injected no space"),
            ):
                result = service.create("space.txt", "data")

            self.assertFalse(result["ok"])
            self.assertEqual(result["error"]["code"], "operation_failed")
            self.assertEqual(result["error"]["details"]["reason"], "no_space")
            self.assertFalse((root / "space.txt").exists())
            self.assertEqual(list(root.glob(".tmp-*")), [])

    def test_file_fsync_failure_leaves_no_target_or_temp_file(self):
        with temporary_service() as (service, root, _store, _sessions):
            with mock.patch(
                "os.fsync",
                side_effect=OSError(errno.EIO, "injected fsync failure"),
            ):
                result = service.create("sync.txt", "data")

            self.assertFalse(result["ok"])
            self.assertEqual(result["error"]["code"], "operation_failed")
            self.assertFalse((root / "sync.txt").exists())
            self.assertEqual(list(root.glob(".tmp-*")), [])

    def test_directory_fsync_failure_guards_created_target(self):
        with tempfile.TemporaryDirectory(prefix="file-ops-failure-") as directory:
            root = Path(directory) / "assistant_files"
            service = self._service_for(FailingDirSyncWorkspace(root))
            result = service.create("durable.txt", "data")

            self.assertFalse(result["ok"])
            self.assertEqual(result["error"]["code"], "verification_failed")
            self.assertTrue(result["error"]["details"]["rolled_back"])
            self.assertFalse((root / "durable.txt").exists())
            self.assertEqual(list(root.glob(".tmp-*")), [])

    def test_link_race_is_reported_as_already_exists_and_preserves_target(self):
        with temporary_service() as (service, root, _store, _sessions):
            real_link = fs.link

            def racing_link(source, target, *, dir_fd):
                entry = fs.open_file(
                    target,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                    0o600,
                    dir_fd=dir_fd,
                )
                try:
                    os.write(entry, b"appeared externally")
                finally:
                    os.close(entry)
                return real_link(source, target, dir_fd=dir_fd)

            with mock.patch("file_ops.fs.link", side_effect=racing_link):
                result = service.create("race.txt", "ours")

            self.assertFalse(result["ok"])
            self.assertEqual(result["error"]["code"], "already_exists")
            self.assertEqual(
                (root / "race.txt").read_bytes(), b"appeared externally"
            )
            self.assertEqual(list(root.glob(".tmp-*")), [])

    def test_rename_failure_preserves_original_and_cleans_temp(self):
        with temporary_service() as (service, root, _store, _sessions):
            service.create("rename.txt", "old")
            service.update_request("rename.txt", "new")
            view = service.take_pending_views()[0]

            with mock.patch(
                "file_ops.fs.rename",
                side_effect=OSError(errno.EACCES, "injected rename denial"),
            ):
                result = service.confirm(view.confirmation_id)

            self.assertFalse(result["ok"])
            self.assertEqual(result["error"]["code"], "permission_denied")
            self.assertEqual(
                (root / "rename.txt").read_text(encoding="utf-8"), "old"
            )
            self.assertEqual(list(root.glob(".tmp-*")), [])

    def test_unavailable_link_primitive_fails_closed(self):
        with temporary_service() as (service, root, _store, _sessions):
            with mock.patch("file_ops.fs.link", side_effect=TypeError("unsupported")):
                result = service.create("unsupported.txt", "data")

            self.assertFalse(result["ok"])
            self.assertEqual(result["error"]["code"], "unsupported_platform")
            self.assertFalse((root / "unsupported.txt").exists())
            self.assertEqual(list(root.glob(".tmp-*")), [])


if __name__ == "__main__":
    unittest.main()
