"""Feature 003: speech-to-text and text-to-speech adapters with fakes (FR-006, FR-008, FR-009)."""

import io
import sys
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from jarvis.config import JarvisConfig  # noqa: E402
from jarvis.stt import GroqTranscriber, TranscriptionError, to_wav_bytes  # noqa: E402
from jarvis.tts import EdgeSpeaker, FallbackSpeaker, SpeechError, build_speaker  # noqa: E402


class FakeTranscriptions:
    def __init__(self, results):
        self.results = list(results)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def fake_client(results):
    transcriptions = FakeTranscriptions(results)
    return SimpleNamespace(audio=SimpleNamespace(transcriptions=transcriptions)), transcriptions


class Wav(unittest.TestCase):
    def test_in_memory_wav_is_16bit_mono(self):
        data = to_wav_bytes(np.zeros(1600, dtype=np.float32), 16000)
        with wave.open(io.BytesIO(data)) as w:
            self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()),
                             (1, 2, 16000, 1600))

    def test_clipping(self):
        data = to_wav_bytes(np.array([2.0, -2.0], dtype=np.float32), 16000)
        with wave.open(io.BytesIO(data)) as w:
            pcm = np.frombuffer(w.readframes(2), dtype="<i2")
        self.assertEqual(pcm.tolist(), [32767, -32767])


class Transcriber(unittest.TestCase):
    def test_uploads_from_memory_and_reads_language(self):
        client, calls = fake_client([SimpleNamespace(text=" ازيك ", language="arabic")])
        t = GroqTranscriber("k", ["whisper-large-v3"], client=client).transcribe(np.zeros(800), 16000)
        self.assertEqual((t.text, t.language, t.provider), ("ازيك", "ar", "groq:whisper-large-v3"))
        name, payload = calls.calls[0]["file"]
        self.assertEqual(name, "utterance.wav")
        self.assertIsInstance(payload, bytes)  # no file path: nothing written to disk
        self.assertEqual(calls.calls[0]["response_format"], "verbose_json")

    def test_falls_back_to_next_model(self):
        client, calls = fake_client([TimeoutError(), SimpleNamespace(text="hello", language=None)])
        t = GroqTranscriber("k", ["a", "b"], client=client).transcribe(np.zeros(800), 16000)
        self.assertEqual((t.text, t.language, t.provider), ("hello", "en", "groq:b"))
        self.assertEqual([c["model"] for c in calls.calls], ["a", "b"])

    def test_all_models_fail(self):
        client, _ = fake_client([RuntimeError(), RuntimeError()])
        with self.assertRaises(TranscriptionError):
            GroqTranscriber("k", ["a", "b"], client=client).transcribe(np.zeros(800), 16000)

    def test_empty_model_names_are_skipped(self):
        client, calls = fake_client([SimpleNamespace(text="x", language="en")])
        GroqTranscriber("k", ["a", ""], client=client).transcribe(np.zeros(10), 16000)
        self.assertEqual(len(calls.calls), 1)


def wav_bytes(seconds=0.1, sr=24000):
    return to_wav_bytes(np.zeros(int(seconds * sr), dtype=np.float32), sr)


class Speakers(unittest.TestCase):
    def test_edge_speaker_picks_voice_by_language(self):
        voices, played = [], []
        speaker = EdgeSpeaker("en-GB-RyanNeural", "ar-EG-ShakirNeural",
                              player=lambda s, sr: played.append(sr),
                              synthesize=lambda text, voice: voices.append(voice) or wav_bytes())
        speaker.speak("hi", "en")
        speaker.speak("أهلا", "ar")
        self.assertEqual(voices, ["en-GB-RyanNeural", "ar-EG-ShakirNeural"])
        self.assertEqual(played, [24000, 24000])

    def test_edge_failure_raises_speech_error(self):
        def boom(text, voice):
            raise ConnectionError("offline")

        with self.assertRaises(SpeechError):
            EdgeSpeaker("a", "b", player=lambda s, sr: None, synthesize=boom).speak("hi", "en")

    def test_edge_speaker_retries_a_transient_failure(self):
        attempts, played = [], []

        def flaky(text, voice):
            attempts.append(voice)
            if len(attempts) == 1:
                raise ConnectionError("closed before audio")
            return wav_bytes()

        EdgeSpeaker("a", "b", player=lambda s, sr: played.append(sr), synthesize=flaky).speak("hi", "en")
        self.assertEqual(len(attempts), 2)
        self.assertEqual(played, [24000])

    def test_next_voice_is_tried_when_the_first_fails(self):
        tried = []

        def synth(text, voice):
            tried.append(voice)
            if voice == "ar-EG-ShakirNeural":
                raise ConnectionError("closed before audio")
            return wav_bytes()

        speaker = EdgeSpeaker("en-GB-RyanNeural", "ar-EG-ShakirNeural, ar-EG-SalmaNeural",
                              player=lambda s, sr: None, synthesize=synth)
        speaker.speak("أهلا", "ar")
        self.assertEqual(tried, ["ar-EG-ShakirNeural", "ar-EG-SalmaNeural"])

    def test_fallback_chain_uses_next_speaker(self):
        calls = []

        class Broken:
            def speak(self, text, language):
                calls.append("broken")
                raise SpeechError("x")

        class Works:
            def speak(self, text, language):
                calls.append(("works", text, language))

        FallbackSpeaker([Broken(), Works()]).speak("hello", "en")
        self.assertEqual(calls, ["broken", ("works", "hello", "en")])

    def test_all_speakers_failing_does_not_raise(self):
        class Broken:
            def speak(self, text, language):
                raise SpeechError("x")

        FallbackSpeaker([Broken()]).speak("hello", "en")

    def test_no_player_means_text_only(self):
        settings = SimpleNamespace(GROQ_SOUND_SPEECH_MODEL="m")
        speaker = build_speaker(JarvisConfig(), settings, player=None)
        self.assertEqual([type(s).__name__ for s in speaker.speakers], ["SilentSpeaker"])


if __name__ == "__main__":
    unittest.main()
