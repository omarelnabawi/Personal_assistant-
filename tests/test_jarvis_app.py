"""Feature 003: entry point, lazy imports and text mode (FR-016, FR-017, FR-018, FR-020, SC-007)."""

import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
sys.path.insert(0, str(SRC))

import jarvis_app  # noqa: E402
from helper.config import Settings  # noqa: E402
from jarvis.assistant import AgentReply, JarvisAssistant  # noqa: E402
from jarvis.config import JarvisConfig  # noqa: E402


class Secret:
    def get_secret_value(self):
        return "dummy"


def fake_settings(**overrides):
    values = dict(
        GROQ_API_KEY=Secret(), GROQ_VOICE_MODEL="whisper-large-v3", GROQ_SOUND_SPEECH_MODEL="",
        GROQ_VOICE_FALLBACK_MODEL="whisper-large-v3-turbo", MODEL_REQUEST_TIMEOUT=5.0,
        JARVIS_INPUT_DEVICE=None, JARVIS_OUTPUT_DEVICE=None,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


class Imports(unittest.TestCase):
    def test_importing_jarvis_needs_no_audio_or_tts_library(self):
        # FR-018: run in a clean interpreter and check which modules got loaded.
        code = (
            "import sys; sys.path.insert(0, %r)\n"
            "import jarvis, jarvis_app, jarvis.stt, jarvis.tts, jarvis.audio_io\n"
            "bad = [m for m in ('sounddevice', 'edge_tts', 'soundfile', 'groq') if m in sys.modules]\n"
            "print(','.join(bad))\n" % str(SRC)
        )
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), "")


class Config(unittest.TestCase):
    def test_settings_defaults_exist_for_every_jarvis_field(self):
        # FR-017: an existing .env without JARVIS_* keys keeps working.
        for name in ("JARVIS_NAME", "JARVIS_VOICE_EN", "JARVIS_VOICE_AR", "JARVIS_FOLLOW_UP_SECONDS",
                     "JARVIS_CLAP_MIN_PEAK", "JARVIS_CHIMES", "GROQ_VOICE_FALLBACK_MODEL"):
            with self.subTest(name=name):
                self.assertFalse(Settings.model_fields[name].is_required())

    def test_from_settings_maps_values(self):
        settings = fake_settings(JARVIS_NAME="Friday", JARVIS_FOLLOW_UP_SECONDS=3.0,
                                 JARVIS_CLAP_MIN_PEAK=0.1, JARVIS_VOICE_AR="ar-EG-SalmaNeural")
        cfg = JarvisConfig.from_settings(settings, owner_name="Omar")
        self.assertEqual((cfg.name, cfg.follow_up_s, cfg.clap_min_peak, cfg.voice_ar, cfg.owner_name),
                         ("Friday", 3.0, 0.1, "ar-EG-SalmaNeural", "Omar"))
        self.assertEqual(JarvisConfig.from_settings(SimpleNamespace()), JarvisConfig())

    def test_env_example_documents_jarvis_settings(self):
        example = (SRC / ".env.example").read_text(encoding="utf-8")
        for name in ("JARVIS_NAME", "JARVIS_VOICE_EN", "JARVIS_VOICE_AR", "JARVIS_CLAP_MIN_PEAK",
                     "JARVIS_FOLLOW_UP_SECONDS", "GROQ_VOICE_FALLBACK_MODEL"):
            self.assertIn(name, example)


class Cli(unittest.TestCase):
    def test_flags(self):
        args = jarvis_app.parse_args(["--text", "--once", "--input-device", "2"])
        self.assertTrue(args.text and args.once)
        self.assertEqual(args.input_device, "2")
        with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
            jarvis_app.parse_args(["--text", "--calibrate"])

    def test_list_devices_without_portaudio(self):
        with mock.patch("jarvis.audio_io._sd", side_effect=OSError("PortAudio library not found")), \
                mock.patch("builtins.print"):
            self.assertEqual(jarvis_app.main(["--list-devices"]), 1)

    def test_text_loop(self):
        class Agent:
            questions = []

            def ask(self, text):
                self.questions.append(text)
                return AgentReply("أهلا" if "ازيك" in text else "Hi")

        agent = Agent()
        spoken = []
        speaker = SimpleNamespace(speak=lambda text, lang: spoken.append(lang))
        assistant = JarvisAssistant(JarvisConfig(), None, None, agent, speaker, output=lambda s: None)
        answers = iter(["hello", "", "ازيك", "goodbye", "never reached"])
        with mock.patch("builtins.print"):
            jarvis_app.text_loop(assistant, read=lambda prompt: next(answers))
        self.assertEqual(agent.questions, ["hello", "ازيك"])
        self.assertEqual(spoken, ["en", "ar", "en"])

    def test_text_mode_main_saves_memory_on_exit(self):
        # FR-020 / SC-007: no microphone and no audio output, still answers and saves memory.
        import core

        with mock.patch("helper.get_settings", return_value=fake_settings()), \
                mock.patch.object(core, "init") as init, \
                mock.patch.object(core, "finish_conversation") as finish, \
                mock.patch.object(core, "USER_NAME", "Omar"), \
                mock.patch.object(core, "ask_detailed",
                                  return_value=SimpleNamespace(reply="Hello Omar", pending_actions=[])) as ask, \
                mock.patch("builtins.input", side_effect=["hi", "exit"]), \
                mock.patch("builtins.print"):
            self.assertEqual(jarvis_app.main(["--text", "--mute-voice"]), 0)
        init.assert_called_once()
        ask.assert_called_once_with("hi")
        finish.assert_called_once()


if __name__ == "__main__":
    unittest.main()
