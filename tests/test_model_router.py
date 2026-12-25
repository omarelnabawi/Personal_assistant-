"""Phase 0 tests for model routing (B-03, B-14)."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

from langchain_core.messages import AIMessage, HumanMessage  # noqa: E402

from controllers import model_router  # noqa: E402
from helper.config import Settings  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


class _FakeSecret:
    def get_secret_value(self) -> str:
        return "dummy"


def _settings() -> SimpleNamespace:
    return SimpleNamespace(
        GEMINI_FALLBACK_MODEL="gemini-test",
        Model_TEMPERATURE=0.0,
        GOOGLE_API_KEY=_FakeSecret(),
    )


class _FakeGeminiChat:
    instances = []

    def __init__(self, **kwargs):
        self.bind_calls = []
        _FakeGeminiChat.instances.append(self)

    def bind_tools(self, tools):
        self.bind_calls.append(tools)
        return self

    def invoke(self, prompt):
        return AIMessage(content=[{"type": "text", "text": "OK"}])


class FailoverArgumentsTests(unittest.TestCase):
    """B-03: stage must not be passed into the tools parameter."""

    def test_groq_failure_forwards_tools_and_stage_to_gemini(self):
        settings = _settings()
        tools = [object()]
        sentinel = object()

        with mock.patch.object(
            model_router, "_try_groq", side_effect=RuntimeError("all groq models failed")
        ), mock.patch.object(
            model_router, "_try_gemini", return_value=sentinel
        ) as gemini:
            result = model_router.get_working_chat(
                settings, [HumanMessage(content="hi")], tools=tools, stage="Call Model"
            )

        self.assertIs(result, sentinel)
        gemini.assert_called_once_with(
            settings, mock.ANY, tools=tools, stage="Call Model"
        )


class GeminiBindingTests(unittest.TestCase):
    """B-03/B-14: real tools are bound; block content is normalised later."""

    def setUp(self):
        _FakeGeminiChat.instances.clear()

    def test_no_tools_does_not_call_bind_tools(self):
        with mock.patch.object(model_router, "ChatGoogleGenerativeAI", _FakeGeminiChat):
            model_router._try_gemini(_settings(), [], tools=None, stage="test")

        self.assertEqual(_FakeGeminiChat.instances[-1].bind_calls, [])

    def test_tools_are_bound_as_a_list_of_objects(self):
        tools = [object(), object()]
        with mock.patch.object(model_router, "ChatGoogleGenerativeAI", _FakeGeminiChat):
            model_router._try_gemini(_settings(), [], tools=tools, stage="test")

        self.assertEqual(_FakeGeminiChat.instances[-1].bind_calls, [tools])

    def test_gemini_errors_are_wrapped_as_runtime_error(self):
        class ExplodingChat(_FakeGeminiChat):
            def invoke(self, prompt):
                raise ValueError("boom")

        with mock.patch.object(model_router, "ChatGoogleGenerativeAI", ExplodingChat):
            with self.assertRaises(RuntimeError) as ctx:
                model_router._try_gemini(_settings(), [], tools=None, stage="test")

        self.assertIn("boom", str(ctx.exception))


class ExtractTextTests(unittest.TestCase):
    """B-14: Gemini returns a list of content blocks, not a string."""

    def test_string_content(self):
        message = AIMessage(content="hello")
        self.assertEqual(model_router.extract_text(message), "hello")

    def test_content_blocks(self):
        message = AIMessage(
            content=[
                {"type": "text", "text": "hel"},
                {"type": "text", "text": "lo"},
            ]
        )
        self.assertEqual(model_router.extract_text(message), "hello")

    def test_plain_string_input(self):
        self.assertEqual(model_router.extract_text("raw"), "raw")

    def test_list_without_text_blocks(self):
        message = AIMessage(content=[{"type": "image", "url": "x"}])
        self.assertEqual(model_router.extract_text(message), "")


class UsageLoggingTests(unittest.TestCase):
    """B-08: telemetry must never break a successful model response."""

    def test_missing_output_token_details_does_not_raise(self):
        response = AIMessage(
            content="ok",
            usage_metadata={
                "input_tokens": 10,
                "output_tokens": 5,
                "total_tokens": 15,
            },
        )
        model_router._log_usage(response, "test")

    def test_zero_output_tokens_does_not_divide_by_zero(self):
        response = AIMessage(
            content="ok",
            usage_metadata={
                "input_tokens": 10,
                "output_tokens": 0,
                "total_tokens": 10,
                "output_token_details": {},
            },
        )
        model_router._log_usage(response, "test")


class SanitizeMessagesTests(unittest.TestCase):
    """D-10: sanitising must not mutate caller-owned messages."""

    def test_original_message_is_not_mutated(self):
        original = HumanMessage(content="bad\ud800text")
        sanitized = model_router.sanitize_messages([original])

        self.assertEqual(original.content, "bad\ud800text")
        self.assertNotIn("\ud800", sanitized[0].content)


class StructuredFallbackTests(unittest.TestCase):
    """E-06: structured extraction also falls back to Gemini."""

    def test_gemini_receives_the_schema_when_groq_is_unavailable(self):
        settings = SimpleNamespace(
            GEMINI_FALLBACK_MODEL="gemini-test",
            Model_TEMPERATURE=0.0,
            GOOGLE_API_KEY=_FakeSecret(),
            fallback_models_list=[],
            Model_MAX_TOKENS=100,
            MODEL_REQUEST_TIMEOUT=5,
        )
        sentinel = object()

        class FakeStructuredChat:
            def __init__(self, **kwargs):
                self.schema = None

            def with_structured_output(self, schema, method=None):
                self.schema = schema
                return self

            def invoke(self, prompt):
                return sentinel

        with mock.patch.object(
            model_router, "ChatGoogleGenerativeAI", FakeStructuredChat
        ):
            result = model_router.get_working_chat_structured(
                settings, [HumanMessage(content="hi")], dict
            )

        self.assertIs(result, sentinel)


class FallbackConfigurationTests(unittest.TestCase):
    """T064: the approved fallback order must stay explicit and ordered."""

    def test_fallback_list_preserves_configured_order(self):
        settings = Settings.model_construct(
            GROQ_FALLBACK_MODELS="openai/gpt-oss-120b, qwen/qwen3.8-27b ,openai/gpt-oss-20b"
        )
        self.assertEqual(
            settings.fallback_models_list,
            ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"],
        )

    def test_example_env_declares_verified_fallback_ids(self):
        text = (ROOT / "src" / ".env.example").read_text(encoding="utf-8")
        self.assertIn(
            "GROQ_FALLBACK_MODELS=openai/gpt-oss-120b,qwen/qwen3.8-27b,openai/gpt-oss-20b",
            text,
        )
        self.assertIn("GEMINI_FALLBACK_MODEL=gemini-3.1-flash-lite", text)
        self.assertNotIn("qwen3-32b", text)
        self.assertNotIn("GEMINI_FALLBACK_MODEL=gemini-2.0-flash", text)


if __name__ == "__main__":
    unittest.main()
