"""CLI confirmation tests (US3/US5)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

import app  # noqa: E402
import core  # noqa: E402
import file_ops  # noqa: E402
from tests.test_file_ops_support import temporary_service  # noqa: E402


class CliConfirmationTests(unittest.TestCase):
    def setUp(self):
        self._context = temporary_service()
        self.service, self.root, _store, _sessions = self._context.__enter__()
        self._previous = file_ops.get_service()
        file_ops.set_service(self.service)
        self._ensure_patch = mock.patch.object(core, "_ensure_initialized", lambda: None)
        self._ensure_patch.start()

    def tearDown(self):
        self._ensure_patch.stop()
        file_ops.set_service(self._previous)
        self._context.__exit__(None, None, None)

    def _action(self):
        self.service.create("a.txt", "old")
        self.service.update_request("a.txt", "new")
        return self.service.take_pending_views()[0].as_dict()

    def test_typed_confirm_calls_backend_directly(self):
        action = self._action()
        with mock.patch("builtins.input", return_value="confirm"), mock.patch(
            "builtins.print"
        ), mock.patch.object(
            app.core, "confirm_action", wraps=app.core.confirm_action
        ) as confirm:
            app._handle_pending_actions([action])
        confirm.assert_called_once()
        self.assertEqual(confirm.call_args.kwargs["decision"], "confirm")
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "new")

    def test_ambiguous_spoken_like_input_cancels(self):
        action = self._action()
        with mock.patch("builtins.input", return_value="yes"), mock.patch("builtins.print"):
            app._handle_pending_actions([action])
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "old")

    def test_typed_cancel_does_not_change(self):
        action = self._action()
        with mock.patch("builtins.input", return_value="cancel"), mock.patch("builtins.print"):
            app._handle_pending_actions([action])
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "old")

    def test_eof_cancels(self):
        action = self._action()
        with mock.patch("builtins.input", side_effect=EOFError), mock.patch("builtins.print"):
            with self.assertRaises(EOFError):
                app._handle_pending_actions([action])
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "old")

    def test_keyboard_interrupt_cancels(self):
        action = self._action()
        with mock.patch("builtins.input", side_effect=KeyboardInterrupt), mock.patch("builtins.print"):
            with self.assertRaises(KeyboardInterrupt):
                app._handle_pending_actions([action])
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "old")

    def test_text_turn_uses_single_agent_call_and_then_confirmation(self):
        action = self._action()
        with mock.patch.object(app.core, "ask", return_value="reply") as ask, mock.patch.object(
            app.core, "take_pending_actions", return_value=[action]
        ), mock.patch.object(app, "_handle_pending_actions") as handle, mock.patch("builtins.print"):
            reply = app._ask_text_turn("please update")
        self.assertEqual(reply, "reply")
        ask.assert_called_once_with("please update")
        handle.assert_called_once_with([action])

    def test_preview_display_escapes_terminal_controls(self):
        action = self._action()
        action["preview"]["text"] = "safe\x1b[31mred\x07"
        printed = []
        with mock.patch("builtins.input", return_value="cancel"), mock.patch(
            "builtins.print", side_effect=lambda *args, **kwargs: printed.append(" ".join(map(str, args)))
        ):
            app._handle_pending_actions([action])
        output = "\n".join(printed)
        self.assertIn("\\x1b", output)
        self.assertNotIn("\x1b[31m", output)


    def test_disabled_delete_is_reported_and_changes_nothing(self):
        # Phase 9 T079: identical settings enforcement through the CLI.
        self.service.create("a.txt", "old")
        self.service.delete_request("a.txt")
        view = self.service.take_pending_views()[0].as_dict()
        self.service.file_settings.set_allow_delete(False)
        printed = []
        with mock.patch("builtins.input", return_value="confirm"), mock.patch(
            "builtins.print",
            side_effect=lambda *args, **kwargs: printed.append(
                " ".join(map(str, args))
            ),
        ):
            app._handle_pending_actions([view])
        output = "\n".join(printed).lower()
        self.assertIn("disabled", output)
        # Nothing happened: file unchanged, action still pending for retry.
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "old")
        self.assertEqual(self.service.pending_count(), 1)


    # ------------------------------------------------------------------
    # Phase 9 T086: create pending actions through the CLI surface
    # ------------------------------------------------------------------
    def test_pending_create_prints_complete_control_safe_content(self):
        content = "line one\n\x1b[31mred\x07\nline three"
        self.service.create_request("notes/new.md", content)
        view = self.service.take_pending_views()[0].as_dict()
        printed = []
        with mock.patch("builtins.input", return_value="cancel"), mock.patch(
            "builtins.print",
            side_effect=lambda *args, **kwargs: printed.append(
                " ".join(map(str, args))
            ),
        ):
            app._handle_pending_actions([view])
        output = "\n".join(printed)
        # The complete proposed content is shown — first and last lines.
        self.assertIn("line one", output)
        self.assertIn("line three", output)
        # Every terminal control in it is escaped, never emitted raw.
        self.assertNotIn("\x1b[31m", output)
        self.assertNotIn("\x07", output)
        self.assertIn("\\x1b", output)
        self.assertIn("\\x07", output)
        # Create-specific labelling: complete content, not a bounded preview.
        self.assertIn("complete proposed content", output)
        # A create has no existing file: no bogus "None bytes" lines.
        self.assertNotIn("None bytes", output)
        # Cancelled: nothing was created, not even parent folders.
        self.assertFalse((self.root / "notes").exists())
        self.assertEqual(self.service.pending_count(), 0)

    def test_typed_confirm_and_cancel_execute_without_model_call(self):
        self.service.create_request("notes/yes.md", "confirmed content\n")
        view = self.service.take_pending_views()[0].as_dict()
        with mock.patch("builtins.input", return_value="confirm"), mock.patch(
            "builtins.print"
        ), mock.patch.object(app.core, "ask", wraps=app.core.ask) as ask:
            app._handle_pending_actions([view])
        ask.assert_not_called()
        self.assertEqual(
            (self.root / "notes/yes.md").read_text(encoding="utf-8"),
            "confirmed content\n",
        )
        self.assertEqual(self.service.pending_count(), 0)

        self.service.create_request("notes/no.md", "never\n")
        view = self.service.take_pending_views()[0].as_dict()
        with mock.patch("builtins.input", return_value="cancel"), mock.patch(
            "builtins.print"
        ), mock.patch.object(app.core, "ask", wraps=app.core.ask) as ask:
            app._handle_pending_actions([view])
        ask.assert_not_called()
        self.assertFalse((self.root / "notes/no.md").exists())
        self.assertEqual(self.service.pending_count(), 0)

    def test_disabled_refusal_is_actionable_without_inventing_a_card(self):
        self.service.create("a.txt", "old")
        self.service.delete_request("a.txt")
        view = self.service.take_pending_views()[0].as_dict()
        self.service.file_settings.set_allow_delete(False)
        printed = []
        with mock.patch("builtins.input", return_value="confirm"), mock.patch(
            "builtins.print",
            side_effect=lambda *args, **kwargs: printed.append(
                " ".join(map(str, args))
            ),
        ):
            app._handle_pending_actions([view])
        output = "\n".join(printed)
        lower = output.lower()
        self.assertIn("not completed", lower)
        self.assertIn("disabled", lower)
        # The enable-the-permission next step is explicit (T087).
        self.assertIn("next step", lower)
        self.assertIn("enable the permission", lower)
        # Exactly one confirmation banner and one typed prompt — the refusal
        # relays a settings denial, it never invents a confirmation card.
        self.assertEqual(
            output.count("=== FILE ACTION REQUIRES CONFIRMATION ==="), 1
        )
        self.assertEqual(output.count("Type 'confirm' to proceed"), 1)
        # Nothing changed; the action stays pending.
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "old")
        self.assertEqual(self.service.pending_count(), 1)


if __name__ == "__main__":
    unittest.main()
