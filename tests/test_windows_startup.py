"""Native Windows lacks O_NOFOLLOW/dir_fd: startup must still work, file tools stay closed."""

import io
import sys
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

import core  # noqa: E402
import jarvis_app  # noqa: E402
from file_ops import ErrorCode, ToolError  # noqa: E402
from file_ops.service import FileOperationsService  # noqa: E402


class StartupWithoutSecureFileOps(unittest.TestCase):
    def _init_with(self, error):
        with mock.patch.object(FileOperationsService, "ensure_workspace", side_effect=error), \
                mock.patch("builtins.input", side_effect=AssertionError("no prompt")):
            return core.init(create_sound_folder=False)

    def test_unsupported_platform_does_not_block_startup(self):
        self._init_with(ToolError(ErrorCode.UNSUPPORTED_PLATFORM, path=None))
        self.assertTrue(core.is_initialized())

    def test_other_workspace_errors_still_fail(self):
        with self.assertRaises(ToolError):
            self._init_with(ToolError(ErrorCode.WORKSPACE_UNAVAILABLE, path=None))


class Utf8Console(unittest.TestCase):
    def test_arabic_prints_on_a_code_page_stream(self):
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="cp1252")
        with mock.patch.object(sys, "stdout", stream), mock.patch.object(sys, "stderr", stream):
            jarvis_app._utf8_console()
            print("سلمى ✅")
            stream.flush()
        self.assertEqual(raw.getvalue().decode("utf-8").strip(), "سلمى ✅")


if __name__ == "__main__":
    unittest.main()
