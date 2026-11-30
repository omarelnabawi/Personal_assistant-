"""Tests for best-effort long-term memory persistence (B-06)."""

import sys
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

from langchain_core.messages import AIMessage, HumanMessage  # noqa: E402

import memory.extractor as extractor  # noqa: E402


class ExtractionFailureTests(unittest.TestCase):
    def test_failed_extraction_still_saves_counter_and_profile(self):
        messages = [HumanMessage(content="hi"), AIMessage(content="hello")]
        stored = {"conversation_count": 4, "personal_info": {"name": "Tester"}}

        with mock.patch.object(
            extractor, "get_user_info", return_value=stored
        ), mock.patch.object(
            extractor,
            "get_working_chat_structured",
            side_effect=RuntimeError("structured output failed"),
        ), mock.patch.object(extractor, "save_user_info") as save:
            result = extractor.extract_and_merge("u1", messages, settings=None)

        save.assert_called_once()
        saved_record = save.call_args.args[1]
        self.assertEqual(saved_record["conversation_count"], 5)
        self.assertEqual(saved_record["personal_info"], {"name": "Tester"})
        self.assertEqual(result["conversation_count"], 5)

    def test_empty_conversation_is_not_counted(self):
        with mock.patch.object(
            extractor, "get_user_info", return_value={"conversation_count": 2, "personal_info": {}}
        ), mock.patch.object(extractor, "save_user_info") as save:
            result = extractor.extract_and_merge("u1", [], settings=None)

        save.assert_not_called()
        self.assertEqual(result["conversation_count"], 2)


class MergeOnSuccessTests(unittest.TestCase):
    def test_extracted_profile_is_deep_merged(self):
        messages = [HumanMessage(content="I work at IBM")]
        stored = {
            "conversation_count": 0,
            "personal_info": {"name": "Tester", "languages": {"Arabic": "native"}},
        }

        class FakeInfo:
            def model_dump(self, exclude_none=True):
                return {"current_role": "AI Engineer", "languages": {"English": "B2"}}

        with mock.patch.object(
            extractor, "get_user_info", return_value=stored
        ), mock.patch.object(
            extractor, "get_working_chat_structured", return_value=FakeInfo()
        ), mock.patch.object(extractor, "save_user_info") as save:
            extractor.extract_and_merge("u1", messages, settings=None)

        saved_record = save.call_args.args[1]
        self.assertEqual(saved_record["personal_info"]["current_role"], "AI Engineer")
        self.assertEqual(
            saved_record["personal_info"]["languages"],
            {"Arabic": "native", "English": "B2"},
        )
        self.assertEqual(saved_record["conversation_count"], 1)


if __name__ == "__main__":
    unittest.main()
