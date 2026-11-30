"""Tests for the summarisation state machine (B-04)."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage  # noqa: E402
from langgraph.graph.message import add_messages  # noqa: E402

import agent.nodes as nodes  # noqa: E402

SETTINGS = SimpleNamespace(MAX_MESSAGES=5, KEEP_RECENT=3)


def _fake_summary_response():
    return AIMessage(content="ROLLING SUMMARY")


def _apply(messages, update):
    return add_messages(messages, update.get("messages", []))


class SummarizationTests(unittest.TestCase):
    def _initial(self):
        return [
            SystemMessage(content="base prompt", id="system-prompt"),
            SystemMessage(content="personal context", id="personal-context"),
        ]

    def test_summary_is_inserted_before_recent_messages(self):
        messages = self._initial()
        for turn in range(4):
            messages = add_messages(
                messages,
                [HumanMessage(content=f"q{turn}"), AIMessage(content=f"a{turn}")],
            )

        with mock.patch.object(
            nodes, "get_working_chat", return_value=_fake_summary_response()
        ):
            update = nodes.summarize_if_needed({"messages": messages}, SETTINGS)

        result = _apply(messages, update)
        prompt = nodes._messages_with_summary(
            {"messages": result, "summary": update["summary"]}
        )

        self.assertEqual(prompt[0].id, "system-prompt")
        self.assertEqual(prompt[1].id, "personal-context")
        self.assertEqual(prompt[2].type, "system")
        self.assertIn("ROLLING SUMMARY", prompt[2].content)

        newest_human = max(i for i, m in enumerate(prompt) if m.type == "human")
        self.assertLess(2, newest_human)
        self.assertTrue(prompt[-1].type in ("human", "ai"))

    def test_context_is_bounded_and_summarised_once_per_crossing(self):
        messages = self._initial()
        summary = ""
        summary_calls = 0

        def fake_chat(*args, **kwargs):
            nonlocal summary_calls
            summary_calls += 1
            return AIMessage(content=f"summary {summary_calls}")

        with mock.patch.object(nodes, "get_working_chat", side_effect=fake_chat):
            for turn in range(50):
                messages = add_messages(
                    messages,
                    [HumanMessage(content=f"q{turn}"), AIMessage(content=f"a{turn}")],
                )
                update = nodes.summarize_if_needed(
                    {"messages": messages, "summary": summary}, SETTINGS
                )
                messages = _apply(messages, update)
                summary = update.get("summary", summary)

                conversation = [m for m in messages if m.type != "system"]
                self.assertLessEqual(len(conversation), SETTINGS.MAX_MESSAGES)
                self.assertFalse(
                    any(m.additional_kwargs.get("is_summary") for m in messages)
                )

        system_messages = [m for m in messages if m.type == "system"]
        self.assertEqual(len(system_messages), 2)
        self.assertTrue(summary)
        self.assertGreater(summary_calls, 0)

    def test_below_threshold_does_nothing(self):
        messages = [
            SystemMessage(content="base"),
            HumanMessage(content="q"),
            AIMessage(content="a"),
        ]
        with mock.patch.object(nodes, "get_working_chat") as chat:
            update = nodes.summarize_if_needed({"messages": messages}, SETTINGS)
        self.assertEqual(update, {})
        chat.assert_not_called()


if __name__ == "__main__":
    unittest.main()
