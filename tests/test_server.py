"""Phase 0 tests for the FastAPI entry point and imports (B-01, B-09)."""

import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

# Neutralise import-time side effects before importing the server.
with mock.patch.object(Path, "mkdir"), mock.patch(
    "builtins.input", side_effect=AssertionError("input() must not run at import")
):
    import server  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402


def _run_isolated(code: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(SRC)
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(SRC),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


class ChatEndpointTests(unittest.TestCase):
    def setUp(self):
        # No context manager => no lifespan startup/shutdown (no memory save).
        self.client = TestClient(server.app)

    def test_empty_message_returns_400(self):
        response = self.client.post("/chat", json={"message": "   "})
        self.assertEqual(response.status_code, 400)

    def test_reply_is_returned(self):
        with mock.patch.object(server, "ask", return_value="hello") as ask:
            response = self.client.post("/chat", json={"message": "hi"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"reply": "hello"})
        ask.assert_called_once_with("hi")

    def test_agent_failure_returns_500(self):
        with mock.patch.object(server, "ask", side_effect=RuntimeError("boom")):
            response = self.client.post("/chat", json={"message": "hi"})
        self.assertEqual(response.status_code, 500)

    def test_new_chat_calls_new_conversation(self):
        with mock.patch.object(server, "new_conversation") as new_conversation:
            response = self.client.post("/new_chat")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        new_conversation.assert_called_once_with()


class ImportTests(unittest.TestCase):
    """B-01/B-09: both entry points import without side effects or audio libs."""

    def test_server_imports_in_fresh_interpreter(self):
        code = (
            "import pathlib, unittest.mock as mock\n"
            "with mock.patch.object(pathlib.Path, 'mkdir'), "
            "mock.patch('builtins.input', side_effect=AssertionError('input called')):\n"
            "    import server\n"
            "print('ok')\n"
        )
        result = _run_isolated(code)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_app_imports_without_voice_packages(self):
        code = (
            "import pathlib, sys, unittest.mock as mock\n"
            "with mock.patch.object(pathlib.Path, 'mkdir'), "
            "mock.patch('builtins.input', side_effect=AssertionError('input called')):\n"
            "    import app\n"
            "assert 'voice' not in sys.modules, 'voice was imported eagerly'\n"
            "print('ok')\n"
        )
        result = _run_isolated(code)
        self.assertEqual(result.returncode, 0, result.stderr)


    def test_core_import_has_no_side_effects(self):
        code = (
            "import sys, core\n"
            "assert core.state == {'messages': []}\n"
            "assert core.folder_path is None\n"
            "assert core.is_initialized() is False\n"
            "assert 'voice' not in sys.modules\n"
            "print('ok')\n"
        )
        result = _run_isolated(code)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
