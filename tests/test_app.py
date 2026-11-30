"""Tests for CLI lifecycle guarantees (B-06, B-09)."""

import sys
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

import app  # noqa: E402


class MainLifecycleTests(unittest.TestCase):
    def test_finish_runs_after_normal_exit(self):
        with mock.patch.object(app.core, "init"), mock.patch.object(
            app.core, "finish_conversation"
        ) as finish, mock.patch("builtins.input", return_value="exit"):
            app.main()

        finish.assert_called_once_with()

    def test_finish_runs_on_keyboard_interrupt(self):
        with mock.patch.object(app.core, "init"), mock.patch.object(
            app.core, "finish_conversation"
        ) as finish, mock.patch(
            "builtins.input", side_effect=KeyboardInterrupt
        ):
            app.main()

        finish.assert_called_once_with()

    def test_missing_voice_stack_falls_back_to_text_mode(self):
        inputs = iter(["record", "hello", "exit"])
        with mock.patch.object(app.core, "init"), mock.patch.object(
            app.core, "finish_conversation"
        ), mock.patch.object(
            app, "_load_voice", side_effect=OSError("PortAudio library not found")
        ), mock.patch.object(
            app, "next_turn_number", return_value=1
        ), mock.patch.object(
            app.core, "ask", return_value="text reply"
        ) as ask, mock.patch(
            "builtins.input", side_effect=lambda *_: next(inputs)
        ), mock.patch("builtins.print"):
            app.main()

        ask.assert_called_once_with("hello")


if __name__ == "__main__":
    unittest.main()
