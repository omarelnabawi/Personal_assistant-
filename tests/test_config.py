"""Phase 0 tests for configuration loading (B-02, B-05)."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"

# Names that Settings reads; cleared from the subprocess env so that
# .env / .env.example content is what actually gets validated.
_SETTINGS_KEYS = {
    "GROQ_API_KEY",
    "GOOGLE_API_KEY",
    "GROQ_FALLBACK_MODELS",
    "GEMINI_FALLBACK_MODEL",
    "MODEL_TEMPERATURE",
    "MODEL_MAX_TOKENS",
    "MODEL_TOP_P",
    "MODEL_FREQUENCY_PENALTY",
    "MODEL_PRESENCE_PENALTY",
    "MAX_MESSAGES",
    "KEEP_RECENT",
    "LOCAL_USER",
    "TAVILY_API_KEY",
    "GROQ_VOICE_MODEL",
    "GROQ_SOUND_SPEECH_MODEL",
}


def _clean_env() -> dict:
    env = dict(os.environ)
    for key in list(env):
        if key.upper() in _SETTINGS_KEYS:
            env.pop(key)
    env["PYTHONPATH"] = str(SRC)
    return env


def _run(code: str, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(cwd),
        env=_clean_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )


class SettingsCwdTests(unittest.TestCase):
    """B-02: .env must load regardless of the current working directory."""

    def test_settings_load_from_repo_root(self):
        result = _run("from helper import get_settings; get_settings()", REPO)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_settings_load_from_src(self):
        result = _run("from helper import get_settings; get_settings()", SRC)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_settings_load_from_unrelated_cwd(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = _run("from helper import get_settings; get_settings()", Path(tmp))
        self.assertEqual(result.returncode, 0, result.stderr)


class EnvExampleTests(unittest.TestCase):
    """B-05: a fresh install copied from .env.example must validate."""

    def test_env_example_satisfies_settings_schema(self):
        code = (
            "from pathlib import Path\n"
            "from helper.config import Settings\n"
            "example = Path('src/.env.example')\n"
            "Settings(_env_file=example)\n"
            "print('ok')\n"
        )
        result = _run(code, REPO)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
