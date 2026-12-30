"""Windows-only guarantees of the managed workspace."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.test_file_ops_support import make_dir_link, temporary_service  # noqa: E402
from file_ops import fs  # noqa: E402


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class WindowsWorkspaceTests(unittest.TestCase):
    def _confirm(self, service):
        return service.confirm(service.take_pending_views()[0].confirmation_id)

    def test_alternate_data_streams_and_forbidden_characters_are_rejected(self):
        with temporary_service() as (service, root, _store, _sessions):
            service.create("a.txt", "visible")
            for path in ["a.txt:hidden.txt", "a.txt::$DATA.txt", "d:x/b.txt", "what?.txt", "*.txt"]:
                with self.subTest(path=path):
                    self.assertEqual(service.create(path, "x")["error"]["code"], "invalid_path")
                    self.assertEqual(service.read(path)["error"]["code"], "invalid_path")
            self.assertEqual([p.name for p in root.iterdir()], ["a.txt"])

    def test_primitives_refuse_anything_but_one_plain_name(self):
        with temporary_service() as (_service, root, _store, _sessions):
            (root.parent / "outside.txt").write_text("secret", encoding="utf-8")
            (root / "a.txt").write_text("visible", encoding="utf-8")
            root_fd = fs.open_root(str(root))
            self.addCleanup(os.close, root_fd)
            names = ["", ".", "..", "..\\outside.txt", "../outside.txt", str(root), "a\0b"]
            names.append("a.txt::$DATA")  # would open the file itself under a second name
            for name in names:
                with self.subTest(name=name), self.assertRaises(OSError):
                    os.close(fs.open_file(name, os.O_RDONLY, dir_fd=root_fd))

    def test_open_folder_stays_anchored_when_its_path_becomes_a_junction(self):
        with temporary_service() as (_service, root, _store, _sessions):
            (root / "notes").mkdir()
            outside = root.parent / "outside"
            outside.mkdir()
            root_fd = fs.open_root(str(root))
            notes_fd = fs.open_dir("notes", dir_fd=root_fd)
            try:
                (root / "notes").rename(root / "moved")
                make_dir_link(root / "notes", outside)
                os.close(
                    fs.open_file("x.txt", os.O_WRONLY | os.O_CREAT | os.O_EXCL, dir_fd=notes_fd)
                )
                with self.assertRaises(OSError):
                    os.close(fs.open_dir("notes", dir_fd=root_fd))
            finally:
                os.close(notes_fd)
                os.close(root_fd)
            self.assertEqual(list(outside.iterdir()), [])
            self.assertTrue((root / "moved" / "x.txt").exists())

    def test_read_only_file_is_kept_and_leaves_no_temp_file(self):
        with temporary_service() as (service, root, _store, _sessions):
            target = root / "locked.txt"
            target.write_text("old", encoding="utf-8")
            target.chmod(stat.S_IREAD)
            self.addCleanup(lambda: target.exists() and target.chmod(stat.S_IWRITE))

            service.update_request("locked.txt", "new")
            self.assertEqual(self._confirm(service)["error"]["code"], "permission_denied")
            service.delete_request("locked.txt")
            self.assertEqual(self._confirm(service)["error"]["code"], "permission_denied")

            self.assertEqual(target.read_text(encoding="utf-8"), "old")
            self.assertEqual([p.name for p in root.iterdir()], ["locked.txt"])
            target.chmod(stat.S_IWRITE)

    def test_file_locked_by_another_program_is_kept(self):
        with temporary_service() as (service, root, _store, _sessions):
            target = root / "busy.txt"
            target.write_text("old", encoding="utf-8")
            service.update_request("busy.txt", "new")
            # A plain Python handle does not share delete access, like most editors.
            with target.open(encoding="utf-8"):
                result = self._confirm(service)
            self.assertFalse(result["ok"])
            self.assertEqual(target.read_text(encoding="utf-8"), "old")
            self.assertEqual([p.name for p in root.iterdir()], ["busy.txt"])

    def test_arabic_names_and_crlf_content_round_trip(self):
        with temporary_service() as (service, root, _store, _sessions):
            text = "سطر أول\r\nسطر تاني\n"
            self.assertTrue(service.create("ملاحظات/قائمة المهام.txt", text)["ok"])
            self.assertEqual(
                (root / "ملاحظات" / "قائمة المهام.txt").read_bytes(), text.encode("utf-8")
            )
            self.assertEqual(service.read("ملاحظات/قائمة المهام.txt")["content"], text)

    def test_descriptors_are_not_leaked(self):
        with temporary_service() as (service, root, _store, _sessions):
            make_dir_link(root / "link", root.parent)
            probe = os.open(os.devnull, os.O_RDONLY)
            os.close(probe)
            for index in range(20):
                service.create(f"d/{index}.txt", "x")
                service.read(f"d/{index}.txt")
                service.read("link/x.txt")
                service.read("missing/x.txt")
            again = os.open(os.devnull, os.O_RDONLY)
            os.close(again)
            self.assertEqual(again, probe)


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class WindowsOutputTests(unittest.TestCase):
    def test_logging_arabic_to_a_redirected_stream_does_not_fail(self):
        env = {k: v for k, v in os.environ.items() if k not in {"PYTHONUTF8", "PYTHONIOENCODING"}}
        env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
        result = subprocess.run(
            [sys.executable, "-c", "from helper.logger import logger; logger.info('تمام ✅'); print('تمام')"],
            env=env,
            capture_output=True,
            timeout=60,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(result.stdout.decode("utf-8").count("تمام"), 2)


if __name__ == "__main__":
    unittest.main()
