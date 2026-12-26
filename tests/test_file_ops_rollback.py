"""Failure-injection and guarded rollback tests (US4)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from file_ops import fs  # noqa: E402
from file_ops.confirmations import ConfirmationStore  # noqa: E402
from file_ops.errors import ErrorCode, ToolError  # noqa: E402
from file_ops.service import FileOperationsService  # noqa: E402
from file_ops.session import ConversationSessions  # noqa: E402
from file_ops.workspace import ManagedWorkspace, WrittenState  # noqa: E402


def _external_write(fd: int, name: str, content: bytes) -> None:
    entry = fs.open_file(name, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600, dir_fd=fd)
    try:
        os.write(entry, content)
        os.fsync(entry)
    finally:
        os.close(entry)


def _external_replace(fd: int, name: str, content: bytes) -> None:
    """Atomically replace *name* with a new inode in the same directory."""

    temp_name = f".external-{os.getpid()}-{os.urandom(8).hex()}"
    entry = fs.open_file(
        temp_name,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
        0o600,
        dir_fd=fd,
    )
    try:
        offset = 0
        while offset < len(content):
            written = os.write(entry, content[offset:])
            if written <= 0:
                raise OSError("short external write")
            offset += written
        os.fsync(entry)
    finally:
        os.close(entry)
    fs.rename(temp_name, name, dir_fd=fd)


class CreateVerificationFailure(ManagedWorkspace):
    def __init__(self, root, mode="clean"):
        super().__init__(root)
        self.mode = mode

    def _verify_written(self, fd, name, data, written: WrittenState, path):
        if self.mode == "external":
            _external_write(fd, name, b"external replacement")
        raise ToolError(ErrorCode.VERIFICATION_FAILED, path=path, details={"reason": "injected"})


class UpdateVerificationFailure(ManagedWorkspace):
    def __init__(self, root, mode="restore"):
        super().__init__(root)
        self.mode = mode

    def _verify_written(self, fd, name, data, written: WrittenState, path):
        if self.mode == "external":
            _external_write(fd, name, b"newer external")
        elif self.mode == "replace":
            _external_replace(fd, name, b"newer external")
        raise ToolError(ErrorCode.VERIFICATION_FAILED, path=path, details={"reason": "injected"})


class RestoreFailure(UpdateVerificationFailure):
    def __init__(self, root):
        super().__init__(root, mode="restore")
        self.write_calls = 0

    def _write_temp(self, fd, data, mode=None):
        self.write_calls += 1
        if self.write_calls == 2:
            raise ToolError(ErrorCode.OPERATION_FAILED, details={"reason": "injected_restore"})
        return super()._write_temp(fd, data, mode)


class RollbackTests(unittest.TestCase):
    def _service(self, workspace_class, mode=None):
        self._temp = tempfile.TemporaryDirectory(prefix="file-ops-rollback-")
        root = Path(self._temp.name) / "assistant_files"
        workspace = workspace_class(root) if mode is None else workspace_class(root, mode)
        service = FileOperationsService(
            workspace=workspace, store=ConfirmationStore(), sessions=ConversationSessions()
        )
        service.ensure_workspace()
        return service, root

    def tearDown(self):
        temp = getattr(self, "_temp", None)
        if temp is not None:
            temp.cleanup()

    def test_failed_create_removes_matching_new_target(self):
        service, root = self._service(CreateVerificationFailure)
        result = service.create("a.txt", "new")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "verification_failed")
        self.assertTrue(result["error"]["details"]["rolled_back"])
        self.assertFalse((root / "a.txt").exists())

    def test_failed_create_preserves_external_replacement(self):
        service, root = self._service(CreateVerificationFailure, "external")
        result = service.create("a.txt", "new")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "rollback_conflict")
        self.assertFalse(result["error"]["details"]["rolled_back"])
        self.assertEqual((root / "a.txt").read_bytes(), b"external replacement")

    def test_update_verification_failure_restores_old_bytes(self):
        service, root = self._service(UpdateVerificationFailure)
        (root / "a.txt").write_text("old", encoding="utf-8")
        service.update_request("a.txt", "new")
        view = service.take_pending_views()[0]
        result = service.confirm(view.confirmation_id)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "verification_failed")
        self.assertTrue(result["error"]["details"]["rolled_back"])
        self.assertEqual((root / "a.txt").read_text(encoding="utf-8"), "old")

    def test_update_rollback_conflict_preserves_newer_content(self):
        service, root = self._service(UpdateVerificationFailure, "external")
        (root / "a.txt").write_text("old", encoding="utf-8")
        service.update_request("a.txt", "new")
        view = service.take_pending_views()[0]
        result = service.confirm(view.confirmation_id)
        self.assertEqual(result["error"]["code"], "rollback_conflict")
        self.assertFalse(result["error"]["details"]["rolled_back"])
        self.assertEqual((root / "a.txt").read_bytes(), b"newer external")

    def test_update_rollback_conflict_reports_inode_changed(self):
        service, root = self._service(UpdateVerificationFailure, "replace")
        (root / "a.txt").write_text("old", encoding="utf-8")
        service.update_request("a.txt", "new")
        view = service.take_pending_views()[0]
        result = service.confirm(view.confirmation_id)
        self.assertEqual(result["error"]["code"], "rollback_conflict")
        self.assertEqual(result["error"]["details"]["reason"], "inode_changed")
        self.assertFalse(result["error"]["details"]["rolled_back"])
        self.assertEqual((root / "a.txt").read_bytes(), b"newer external")

    def test_restore_failure_returns_rollback_failed(self):
        service, root = self._service(RestoreFailure)
        (root / "a.txt").write_text("old", encoding="utf-8")
        service.update_request("a.txt", "new")
        view = service.take_pending_views()[0]
        result = service.confirm(view.confirmation_id)
        self.assertEqual(result["error"]["code"], "rollback_failed")
        self.assertFalse(result["error"]["details"]["rolled_back"])
        self.assertEqual((root / "a.txt").read_text(encoding="utf-8"), "new")

    def test_external_change_before_confirm_is_stale(self):
        service, root = self._service(ManagedWorkspace)
        service.create("a.txt", "old")
        service.update_request("a.txt", "new")
        view = service.take_pending_views()[0]
        (root / "a.txt").write_text("external", encoding="utf-8")
        result = service.confirm(view.confirmation_id)
        self.assertEqual(result["error"]["code"], "stale_target")
        self.assertEqual((root / "a.txt").read_text(encoding="utf-8"), "external")


if __name__ == "__main__":
    unittest.main()
