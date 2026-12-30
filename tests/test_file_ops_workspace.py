"""Workspace boundary and filesystem primitive tests (FR-001/003/004/005/007)."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.test_file_ops_support import (  # noqa: E402
    make_dir_link,
    make_symlink,
    temporary_service,
    temporary_workspace,
)
from file_ops.errors import ErrorCode, ToolError  # noqa: E402
from file_ops.workspace import ManagedWorkspace  # noqa: E402


class WorkspaceReadTests(unittest.TestCase):
    def test_workspace_is_created_as_real_directory(self):
        with temporary_workspace() as root:
            self.assertTrue(root.is_dir())
            self.assertFalse(root.is_symlink())

    def test_symlink_workspace_is_unavailable(self):
        with temporary_workspace() as root:
            target = root / "real"
            target.mkdir()
            link = root.parent / "workspace-link"
            make_dir_link(link, target)
            workspace = ManagedWorkspace(link)
            with self.assertRaises(ToolError) as caught:
                workspace.ensure()
            self.assertEqual(caught.exception.code, ErrorCode.WORKSPACE_UNAVAILABLE)

    def test_workspace_below_a_linked_folder_is_unavailable(self):
        with temporary_workspace() as root:
            link = root.parent / "linked-parent"
            make_dir_link(link, root)
            with self.assertRaises(ToolError) as caught:
                ManagedWorkspace(link / "assistant_files").ensure()
            self.assertEqual(caught.exception.code, ErrorCode.WORKSPACE_UNAVAILABLE)
            self.assertFalse((root / "assistant_files").exists())

    def test_linked_folder_is_never_entered(self):
        with temporary_service() as (service, root, _store, _sessions):
            outside = root.parent / "outside"
            outside.mkdir()
            (outside / "inside.txt").write_text("secret", encoding="utf-8")
            make_dir_link(root / "linked-dir", outside)

            results = [
                service.read("linked-dir/inside.txt"),
                service.create("linked-dir/new.txt", "x"),
                service.create("linked-dir/deep/new.txt", "x"),
                service.update_request("linked-dir/inside.txt", "x"),
                service.delete_request("linked-dir/inside.txt"),
            ]
            for result in results:
                self.assertEqual(result["error"]["code"], "symlink_violation")
            self.assertEqual([p.name for p in outside.iterdir()], ["inside.txt"])
            self.assertEqual((outside / "inside.txt").read_text(encoding="utf-8"), "secret")

    def test_folder_swapped_for_a_link_after_the_preview_is_rejected(self):
        with temporary_service() as (service, root, _store, _sessions):
            service.create("notes/a.txt", "old")
            service.update_request("notes/a.txt", "new")
            view = service.take_pending_views()[0]
            outside = root.parent / "outside"
            (root / "notes").rename(outside)
            make_dir_link(root / "notes", outside)

            result = service.confirm(view.confirmation_id)

            self.assertEqual(result["error"]["code"], "symlink_violation")
            self.assertEqual((outside / "a.txt").read_text(encoding="utf-8"), "old")

    def test_final_and_parent_symlinks_are_rejected(self):
        with temporary_service() as (service, root, _store, _sessions):
            outside = root.parent / "outside.txt"
            outside.write_text("secret", encoding="utf-8")
            make_symlink(root / "final.txt", outside)
            make_symlink(root / "dangling.txt", root / "missing.txt")
            make_symlink(root / "linked-dir", root.parent, directory=True)
            (root.parent / "inside.txt").write_text("inside", encoding="utf-8")

            for path in ["final.txt", "dangling.txt", "linked-dir/inside.txt"]:
                with self.subTest(path=path):
                    result = service.read(path)
                    self.assertFalse(result["ok"])
                    self.assertEqual(result["error"]["code"], "symlink_violation")

    def test_directory_and_fifo_are_not_regular(self):
        with temporary_service() as (service, root, _store, _sessions):
            (root / "folder.txt").mkdir()
            result = service.read("folder.txt")
            self.assertEqual(result["error"]["code"], "not_a_regular_file")
            if hasattr(os, "mkfifo"):
                os.mkfifo(root / "pipe.txt")
                result = service.read("pipe.txt")
                self.assertEqual(result["error"]["code"], "not_a_regular_file")

    def test_oversized_file_and_invalid_utf8(self):
        with temporary_service() as (service, root, _store, _sessions):
            (root / "big.txt").write_bytes(b"x" * 200_001)
            self.assertEqual(service.read("big.txt")["error"]["code"], "file_too_large")
            (root / "bad.txt").write_bytes(b"\xff\xfe")
            self.assertEqual(service.read("bad.txt")["error"]["code"], "invalid_content")
            (root / "nulcontent.txt").write_bytes(b"abc\x00def")
            self.assertEqual(service.read("nulcontent.txt")["error"]["code"], "invalid_content")

    def test_outside_workspace_is_never_read(self):
        with temporary_service() as (service, root, _store, _sessions):
            (root.parent / "local_user.json").write_text('{"user": "x"}', encoding="utf-8")
            for path in ["../local_user.json", "../../.env", "/etc/passwd.txt", "src/server.py"]:
                with self.subTest(path=path):
                    result = service.read(path)
                    self.assertFalse(result["ok"])
                    self.assertNotIn('{"user": "x"}', str(result))


class WorkspaceWriteTests(unittest.TestCase):
    def test_create_is_atomic_no_overwrite_and_nested(self):
        with temporary_service() as (service, root, _store, _sessions):
            first = service.create("notes/todo.txt", "one")
            self.assertTrue(first["ok"])
            self.assertEqual((root / "notes" / "todo.txt").read_text(encoding="utf-8"), "one")
            second = service.create("notes/todo.txt", "two")
            self.assertEqual(second["error"]["code"], "already_exists")
            self.assertEqual((root / "notes" / "todo.txt").read_text(encoding="utf-8"), "one")
            self.assertEqual(list((root / "notes").glob(".tmp-*")), [])

    def test_create_rejects_symlink_even_if_dangling(self):
        with temporary_service() as (service, root, _store, _sessions):
            make_symlink(root / "target.txt", root / "nothing.txt")
            result = service.create("target.txt", "x")
            self.assertEqual(result["error"]["code"], "symlink_violation")

    def test_update_and_delete_verify(self):
        with temporary_service() as (service, root, _store, _sessions):
            service.create("a.txt", "old")
            request = service.update_request("a.txt", "new")
            self.assertTrue(request["ok"])
            view = service.take_pending_views()[0]
            result = service.confirm(
                view.confirmation_id,
                preview_digest=view.preview_digest,
                path="a.txt",
                operation="update",
            )
            self.assertTrue(result["ok"])
            self.assertEqual((root / "a.txt").read_text(encoding="utf-8"), "new")

            request = service.delete_request("a.txt")
            self.assertTrue(request["ok"])
            view = service.take_pending_views()[0]
            result = service.confirm(
                view.confirmation_id, path="a.txt", operation="delete"
            )
            self.assertTrue(result["ok"])
            self.assertFalse((root / "a.txt").exists())

    def test_create_overflow_never_leaves_partial_file(self):
        with temporary_service() as (service, root, _store, _sessions):
            result = service.create("big.txt", "x" * 200_001)
            self.assertEqual(result["error"]["code"], "file_too_large")
            self.assertFalse((root / "big.txt").exists())
            self.assertEqual(list(root.glob(".tmp-*")), [])


if __name__ == "__main__":
    unittest.main()
