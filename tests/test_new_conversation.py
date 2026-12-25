"""Phase 0 tests for new_conversation() (B-01) and lazy initialisation (B-11)."""

import sys
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

# Importing core must not prompt or create folders any more.
import core  # noqa: E402

from langchain_core.messages import HumanMessage  # noqa: E402


class NewConversationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Neutralise stdin/disk while preparing the module-level state.
        with mock.patch("builtins.input", side_effect=AssertionError("input() must not run")):
            core.init(create_sound_folder=False)

    def setUp(self):
        self._original_messages = list(core.state["messages"])
        self._original_folder = core.folder_path
        self._original_name = core.USER_NAME
        core.folder_path = Path("/tmp/opencode/fake_current_folder")

    def tearDown(self):
        core.state.clear()
        core.state.update({"messages": self._original_messages})
        core.folder_path = self._original_folder
        core.USER_NAME = self._original_name

    def test_saves_then_resets_state_and_switches_folder(self):
        saved = {"conversation_count": 7, "personal_info": {"name": "Tester"}}
        fake_folder = Path("/tmp/opencode/fake_folder")

        with mock.patch.object(
            core, "finish_conversation", return_value=saved
        ) as finish, mock.patch.object(
            core, "_make_sound_folder", return_value=fake_folder
        ) as make_folder:
            core.state["messages"].append(HumanMessage(content="old turn"))
            result = core.new_conversation()

        finish.assert_called_once_with()
        make_folder.assert_called_once_with(7)
        self.assertIs(result, saved)
        self.assertEqual(core.state["messages"][0].type, "system")
        self.assertIn("Tester", core.state["messages"][1].content)
        self.assertEqual(core.folder_path, fake_folder)

    def test_reset_without_personal_info_keeps_only_system_prompt(self):
        saved = {"conversation_count": 0, "personal_info": {}}
        core.USER_NAME = ""
        with mock.patch.object(
            core, "finish_conversation", return_value=saved
        ), mock.patch.object(
            core, "_make_sound_folder", return_value=Path("/tmp/opencode/fake_folder")
        ):
            core.new_conversation()

        self.assertEqual(len(core.state["messages"]), 1)
        self.assertEqual(core.state["messages"][0].type, "system")

    def test_state_object_identity_is_preserved(self):
        state_ref = core.state
        saved = {"conversation_count": 1, "personal_info": {}}
        with mock.patch.object(
            core, "finish_conversation", return_value=saved
        ), mock.patch.object(
            core, "_make_sound_folder", return_value=Path("/tmp/opencode/fake_folder")
        ):
            core.new_conversation()

        self.assertIs(core.state, state_ref)


if __name__ == "__main__":
    unittest.main()
