"""Tests for failed-turn rollback (B-07) and empty-session handling (B-06)."""

import sys
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

import core  # noqa: E402
from langchain_core.messages import AIMessage, HumanMessage  # noqa: E402


class AskRollbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        core.init(create_sound_folder=False)

    def setUp(self):
        self._original_messages = list(core.state["messages"])
        core.state.clear()
        core.state["messages"] = list(self._original_messages)

    def tearDown(self):
        core.state.clear()
        core.state["messages"] = list(self._original_messages)

    def test_failed_invoke_leaves_state_unchanged(self):
        before = list(core.state["messages"])

        with mock.patch.object(core.graph, "invoke", side_effect=RuntimeError("provider down")):
            with self.assertRaises(RuntimeError):
                core.ask("hello")

        self.assertEqual(core.state["messages"], before)

    def test_successful_invoke_commits_history(self):
        reply = AIMessage(content="hi there")
        new_messages = list(core.state["messages"]) + [
            HumanMessage(content="hello", id="human-1"),
            reply,
        ]

        with mock.patch.object(
            core.graph, "invoke", return_value={"messages": new_messages}
        ):
            answer = core.ask("hello")

        self.assertEqual(answer, "hi there")
        self.assertEqual(core.state["messages"][-1].content, "hi there")

    def test_empty_question_does_not_call_graph(self):
        with mock.patch.object(core.graph, "invoke") as invoke:
            self.assertEqual(core.ask("   "), "")
        invoke.assert_not_called()


class FinishConversationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        core.init(create_sound_folder=False)

    def setUp(self):
        self._original_messages = list(core.state["messages"])
        core.state.clear()
        core.state["messages"] = list(self._original_messages)

    def tearDown(self):
        core.state.clear()
        core.state["messages"] = list(self._original_messages)

    def test_empty_session_does_not_extract_or_increment(self):
        with mock.patch.object(core, "extract_and_merge") as extract:
            core.finish_conversation()
        extract.assert_not_called()

    def test_session_with_messages_extracts(self):
        core.state["messages"].append(HumanMessage(content="hi"))
        with mock.patch.object(core, "extract_and_merge", return_value={"ok": True}) as extract:
            result = core.finish_conversation()
        extract.assert_called_once()
        self.assertEqual(result, {"ok": True})


if __name__ == "__main__":
    unittest.main()
