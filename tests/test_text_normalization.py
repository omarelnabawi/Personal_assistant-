"""Phase 0 tests for provider text normalisation (B-14)."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage  # noqa: E402

import agent.nodes as nodes  # noqa: E402
import memory.extractor as extractor  # noqa: E402


class SummarizationTextTests(unittest.TestCase):
    def test_summary_content_is_plain_text(self):
        settings = SimpleNamespace(MAX_MESSAGES=2, KEEP_RECENT=1)
        state = {
            "messages": [
                SystemMessage(content="system"),
                HumanMessage(content="q1"),
                AIMessage(content="a1"),
                HumanMessage(content="q2"),
            ]
        }
        fake_response = AIMessage(content=[{"type": "text", "text": "SUMMARY"}])

        with mock.patch.object(nodes, "get_working_chat", return_value=fake_response):
            update = nodes.summarize_if_needed(state, settings)

        self.assertEqual(
            update["summary"], "SUMMARY"
        )
        self.assertIsInstance(update["summary"], str)


class ExtractorTextTests(unittest.TestCase):
    def test_extraction_prompt_contains_plain_text(self):
        captured = {}

        class FakePersonalInfo:
            def model_dump(self, exclude_none=True):
                return {"name": "Tester"}

        def fake_structured(settings, prompt, schema, stage="x"):
            captured["prompt"] = prompt[0].content
            return FakePersonalInfo()

        messages = [
            HumanMessage(content="hi"),
            AIMessage(content=[{"type": "text", "text": "hello from blocks"}]),
        ]

        with mock.patch.object(
            extractor, "get_working_chat_structured", fake_structured
        ), mock.patch.object(
            extractor, "get_user_info", return_value={"personal_info": {}}
        ), mock.patch.object(extractor, "save_user_info"):
            extractor.extract_and_merge("u1", messages, settings=None)

        self.assertIn("hello from blocks", captured["prompt"])
        self.assertNotIn("{'type': 'text'", captured["prompt"])


if __name__ == "__main__":
    unittest.main()
