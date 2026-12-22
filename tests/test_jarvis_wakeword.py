"""Feature 005: offline wake word "سلمى" next to claps (no vosk or model needed)."""

import builtins
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "src"))
sys.path.insert(0, str(TESTS))

import jarvis_signals as sig  # noqa: E402
from jarvis.assistant import JarvisAssistant  # noqa: E402
from jarvis.clap import WakeEvent  # noqa: E402
from jarvis.config import JarvisConfig  # noqa: E402
from jarvis.wakeword import WakeWordDetector, build_wake_word, ensure_model  # noqa: E402
from test_jarvis_assistant import FakeAgent, FakeSource, FakeSpeaker, FakeTranscriber  # noqa: E402

FRAME = np.zeros(320, dtype=np.float32)


class ScriptedRecognizer:
    """Finishes an "utterance" on chosen calls and returns the given words."""

    created = []

    def __init__(self, grammar, script):
        self.grammar = json.loads(grammar)
        self.script = dict(script)
        self.calls = 0
        self.bytes = 0
        ScriptedRecognizer.created.append(self)

    def AcceptWaveform(self, pcm):  # noqa: N802 - vosk API
        self.calls += 1
        self.bytes += len(pcm)
        return self.calls in self.script

    def Result(self):  # noqa: N802
        words = self.script[self.calls]
        return json.dumps({"result": [{"word": w, "conf": c} for w, c in words]})


def detector(script, threshold=0.7):
    ScriptedRecognizer.created = []
    return WakeWordDetector(lambda g: ScriptedRecognizer(g, script), threshold=threshold)


class Detector(unittest.TestCase):
    def test_grammar_is_only_the_wake_word_and_unknown(self):
        detector({})
        self.assertEqual(ScriptedRecognizer.created[0].grammar, ["salma", "[unk]"])

    def test_wakes_on_confident_wake_word(self):
        d = detector({3: [("[unk]", 1.0), ("salma", 0.92)]})
        events = [d.process(FRAME) for _ in range(5)]
        hits = [e for e in events if e]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].source, "wake_word")
        self.assertAlmostEqual(hits[0].peak, 0.92)
        self.assertAlmostEqual(hits[0].time_s, 0.06)
        self.assertEqual(len(ScriptedRecognizer.created), 2, "reset after a detection")

    def test_ignores_low_confidence_and_unknown(self):
        d = detector({2: [("salma", 0.5)], 4: [("[unk]", 1.0)]})
        self.assertEqual([e for e in (d.process(FRAME) for _ in range(6)) if e], [])

    def test_sends_16bit_pcm(self):
        d = detector({})
        d.process(np.full(320, 2.0, dtype=np.float32))
        self.assertEqual(ScriptedRecognizer.created[0].bytes, 640)


class Availability(unittest.TestCase):
    def test_missing_vosk_means_claps_only(self):
        real_import = builtins.__import__

        def no_vosk(name, *args, **kwargs):
            if name == "vosk":
                raise ImportError("no vosk")
            return real_import(name, *args, **kwargs)

        with mock.patch("builtins.__import__", side_effect=no_vosk):
            self.assertIsNone(build_wake_word(16000, ("salma",), 0.7))

    def test_missing_model_without_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(ensure_model(Path(tmp), download=False))
            (Path(tmp) / "vosk-model-small-en-us-0.15" / "am").mkdir(parents=True)
            self.assertIsNotNone(ensure_model(Path(tmp), download=False))

    def test_config(self):
        from types import SimpleNamespace

        cfg = JarvisConfig.from_settings(SimpleNamespace(JARVIS_WAKE_WORD=False,
                                                         JARVIS_WAKE_WORD_THRESHOLD=0.8))
        self.assertEqual((cfg.wake_word, cfg.wake_word_threshold, cfg.wake_words), (False, 0.8, "salma"))


class FakeWakeWord:
    def __init__(self, fire_at_frame):
        self.fire_at = fire_at_frame
        self.frames = 0
        self.resets = 0

    def process(self, frame):
        self.frames += 1
        if self.frames == self.fire_at:
            return WakeEvent(time_s=0.0, source="wake_word", peak=1.0)
        return None

    def reset(self):
        self.resets += 1


class InTheLoop(unittest.TestCase):
    def test_saying_her_name_wakes_her_like_a_clap(self):
        audio = np.concatenate([sig.silence(1.0), sig.silence(0.3, seed=2), sig.speech_like(1.2),
                                sig.silence(10, seed=3)])
        wake = FakeWakeWord(fire_at_frame=50)        # "سلمى" heard after 1 s
        stt = FakeTranscriber(("افتحي المتصفح", "ar"))
        agent = FakeAgent("حاضر يا حبيبي")
        speaker = FakeSpeaker()
        jarvis = JarvisAssistant(JarvisConfig(persona="salma", owner_name="Omar"), FakeSource(audio), stt,
                                 agent, speaker, output=lambda s: None, wake_word=wake)
        self.assertEqual(jarvis.run(), 1)
        self.assertEqual(agent.questions, ["افتحي المتصفح"])
        self.assertEqual(wake.resets, 1)              # forgets what it heard while awake
        self.assertEqual(speaker.said[0][1], "ar")     # Salma greets in Arabic

    def test_wake_word_detector_is_not_fed_while_awake(self):
        audio = np.concatenate([sig.silence(1.0), sig.speech_like(1.0), sig.silence(10, seed=3)])
        wake = FakeWakeWord(fire_at_frame=50)
        jarvis = JarvisAssistant(JarvisConfig(), FakeSource(audio), FakeTranscriber(("hi", "en")),
                                 FakeAgent("hello"), FakeSpeaker(), output=lambda s: None, wake_word=wake)
        jarvis.run()
        total_frames = int(audio.size / 320)
        self.assertLess(wake.frames, total_frames - 100)


if __name__ == "__main__":
    unittest.main()
