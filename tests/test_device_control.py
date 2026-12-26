"""Launching allow-listed programs on Windows and WSL."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pydantic import ValidationError  # noqa: E402

from tools import device_control  # noqa: E402


class AllowListTests(unittest.TestCase):
    def test_both_platforms_offer_the_same_programs(self):
        self.assertEqual(
            set(device_control.WINDOWS_COMMANDS), set(device_control.WSL_COMMANDS)
        )

    def test_unknown_program_is_rejected_before_launch(self):
        with (
            mock.patch("tools.device_control.subprocess.Popen") as popen,
            self.assertRaises(ValidationError),
        ):
            device_control.open_application.invoke({"app_name": "cmd /c del *"})
        popen.assert_not_called()

    def test_wsl_launch_is_unchanged(self):
        with (
            mock.patch("tools.device_control.sys.platform", "linux"),
            mock.patch("tools.device_control.subprocess.Popen") as popen,
        ):
            device_control._launch("browser", device_control.WSL_COMMANDS["browser"])
        popen.assert_called_once_with(
            ["wslview", "https://www.google.com"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class WindowsLaunchTests(unittest.TestCase):
    def test_built_in_programs_exist_at_their_fixed_paths(self):
        for app_name in ("browser", "terminal", "file_explorer"):
            with self.subTest(app_name=app_name):
                self.assertTrue(Path(device_control.WINDOWS_COMMANDS[app_name][0]).is_file())

    def test_current_folder_is_never_searched(self):
        with tempfile.TemporaryDirectory() as planted, tempfile.TemporaryDirectory() as real:
            Path(planted, "code.cmd").touch()
            Path(real, "code.cmd").touch()
            previous = os.getcwd()
            os.chdir(planted)
            try:
                with mock.patch.dict(os.environ, {"PATH": f".;;{real}"}):
                    found = device_control._find_on_path("code")
                with mock.patch.dict(os.environ, {"PATH": "."}), self.assertRaises(FileNotFoundError):
                    device_control._find_on_path("code")
            finally:
                os.chdir(previous)
            self.assertEqual(Path(found).parent, Path(real))

    def test_missing_program_is_reported(self):
        with mock.patch.dict(os.environ, {"PATH": ""}):
            reply = device_control.open_application.invoke({"app_name": "vscode"})
        self.assertIn("خطأ", reply)


if __name__ == "__main__":
    unittest.main()
