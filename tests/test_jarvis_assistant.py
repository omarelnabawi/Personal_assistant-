"""Feature 003: the Jarvis state machine end to end with synthetic audio and fakes.

Covers FR-003, FR-004, FR-007, FR-008, FR-011..FR-015 and SC-006.
"""

import sys
import unittest
from pathlib import Path

import numpy as np

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "src"))
sys.path.insert(0, str(TESTS))

import jarvis_signals as sig  # noqa: E402
from jarvis.assistant import AgentReply, JarvisAssistant, JarvisState  # noqa: E402
from jarvis.config import JarvisConfig  # noqa: E402
from jarvis.dsp import iter_frames  # noqa: E402
from jarvis.persona import _JARVIS  # noqa: E402
from jarvis.stt import Transcript, TranscriptionError  # noqa: E402

CFG = JarvisConfig(owner_name="Omar")


class FakeSource:
    def __init__(self, signal):
        self._frames = iter_frames(signal, CFG.frame_len)
        self.flushes = 0

    def frames(self):
        return self._frames

    def flush(self):
        self.flushes += 1


class FakeTranscriber:
    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    def transcribe(self, samples, sample_rate):
        self.calls.append(samples.size / sample_rate)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        text, lang = result
        return Transcript(text=text, language=lang, provider="fake", latency_s=0.0)


class FakeAgent:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.questions = []

    def ask(self, text):
        self.questions.append(text)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, AgentReply) else AgentReply(reply)


class FakeSpeaker:
    def __init__(self):
        self.said = []

    def speak(self, text, language):
        self.said.append((text, language))


def conversation_audio(*utterance_seconds, tail_s=10.0):
    """1 s quiet, double clap, then each utterance followed by 2 s of silence, then a long tail."""
    parts = [sig.double_clap(0.35, 0.6, lead_s=1.0, tail_s=0.5)]
    for seconds in utterance_seconds:
        parts += [sig.speech_like(seconds), sig.silence(2.0, seed=5)]
    parts.append(sig.silence(tail_s, seed=6))
    return np.concatenate(parts)


def make(signal, transcriber, agent, **kw):
    states, chimes, printed = [], [], []
    speaker = FakeSpeaker()
    source = FakeSource(signal)
    assistant = JarvisAssistant(
        CFG, source, transcriber, agent, speaker,
        play=lambda samples, sr: chimes.append(samples.size),
        on_state=states.append, output=printed.append, **kw,
    )
    return assistant, speaker, states, chimes, source


class WakeAndAnswer(unittest.TestCase):
    def test_full_cycle(self):
        stt = FakeTranscriber(("what time is it", "en"))
        agent = FakeAgent("It is **ten** o'clock.")
        jarvis, speaker, states, chimes, source = make(conversation_audio(1.5), stt, agent)

        self.assertEqual(jarvis.run(), 1)

        self.assertEqual(agent.questions, ["what time is it"])
        greetings = [g.replace("{owner}", "Omar") for g in _JARVIS["greet"]["en"]]
        self.assertIn(speaker.said[0][0], greetings)                       # FR-004
        self.assertEqual(speaker.said[0][1], "en")
        self.assertEqual(speaker.said[1], ("It is ten o'clock.", "en"))    # FR-010
        self.assertEqual(len(chimes), 2)                                   # wake + sleep
        self.assertEqual(len(stt.calls), 1)
        self.assertGreater(stt.calls[0], 1.4)
        for expected in (JarvisState.WAKING, JarvisState.LISTENING, JarvisState.THINKING,
                         JarvisState.SPEAKING, JarvisState.SLEEPING, JarvisState.STOPPED):
            self.assertIn(expected, states)
        self.assertGreater(source.flushes, 0)                              # FR-013

    def test_arabic_reply_uses_arabic_voice(self):
        stt = FakeTranscriber(("الساعة كام", "ar"))
        agent = FakeAgent("الساعة عشرة.")
        jarvis, speaker, *_ = make(conversation_audio(1.5), stt, agent)
        jarvis.run()
        self.assertEqual(speaker.said[-1], ("الساعة عشرة.", "ar"))

    def test_follow_up_without_a_new_clap(self):
        stt = FakeTranscriber(("first", "en"), ("second", "en"))
        agent = FakeAgent("one", "two")
        jarvis, speaker, *_ = make(conversation_audio(1.2, 1.2), stt, agent)
        self.assertEqual(jarvis.run(), 1)
        self.assertEqual(agent.questions, ["first", "second"])

    def test_silence_after_follow_up_window_goes_to_sleep(self):
        stt = FakeTranscriber(("hi", "en"))
        agent = FakeAgent("hello")
        jarvis, speaker, states, chimes, _ = make(conversation_audio(1.0, tail_s=12), stt, agent)
        jarvis.run()
        self.assertEqual(states[-2:], [JarvisState.SLEEPING, JarvisState.STOPPED])
        self.assertEqual(len(chimes), 2)

    def test_max_wakes_stops_after_one_conversation(self):
        audio = np.concatenate([conversation_audio(1.0), conversation_audio(1.0)])
        stt = FakeTranscriber(("a", "en"), ("b", "en"))
        agent = FakeAgent("x", "y")
        jarvis, *_ = make(audio, stt, agent)
        self.assertEqual(jarvis.run(max_wakes=1), 1)
        self.assertEqual(agent.questions, ["a"])

    def test_two_wakes(self):
        audio = np.concatenate([conversation_audio(1.0), conversation_audio(1.0)])
        stt = FakeTranscriber(("a", "en"), ("b", "en"))
        agent = FakeAgent("x", "y")
        jarvis, *_ = make(audio, stt, agent)
        self.assertEqual(jarvis.run(), 2)
        self.assertEqual(agent.questions, ["a", "b"])


class PrivacyAndSafety(unittest.TestCase):
    def test_nothing_is_transcribed_while_asleep(self):
        # FR-003 / Principle VIII: speech without a double clap never reaches STT.
        audio = np.concatenate([sig.silence(1), sig.speech_like(5), sig.silence(1), sig.speech_like(3)])
        stt = FakeTranscriber()
        jarvis, speaker, states, chimes, _ = make(audio, stt, FakeAgent())
        self.assertEqual(jarvis.run(), 0)
        self.assertEqual(stt.calls, [])
        self.assertEqual(speaker.said, [])

    def test_goodbye_sleeps_without_calling_the_agent(self):
        stt = FakeTranscriber(("خلاص يا جارفيس", "ar"))
        agent = FakeAgent()
        jarvis, speaker, *_ = make(conversation_audio(1.0, 1.0), stt, agent)
        jarvis.run()
        self.assertEqual(agent.questions, [])
        self.assertEqual(speaker.said[-1][1], "ar")
        self.assertIn(speaker.said[-1][0], _JARVIS["goodbye"]["ar"])

    def test_pending_actions_need_typed_confirmation(self):
        handled = []
        pending = [{"confirmation_id": "t1", "operation": "delete"}]
        stt = FakeTranscriber(("delete notes.txt", "en"))
        agent = FakeAgent(AgentReply("I prepared the deletion.", pending))
        jarvis, speaker, *_ = make(conversation_audio(1.0), stt, agent, confirm_handler=handled.append)
        jarvis.run()
        self.assertEqual(handled, [pending])
        self.assertIn((_JARVIS["confirm_needed"]["en"][0], "en"), speaker.said)

    def test_spoken_yes_is_just_another_question(self):
        # A spoken "yes" after a pending action goes to the agent as text; it is
        # never routed to the confirmation API.
        handled = []
        stt = FakeTranscriber(("delete it", "en"), ("yes", "en"))
        agent = FakeAgent(AgentReply("Confirm on screen.", [{"confirmation_id": "t"}]), "Okay.")
        jarvis, *_ = make(conversation_audio(1.0, 1.0), stt, agent, confirm_handler=handled.append)
        jarvis.run()
        self.assertEqual(len(handled), 1)
        self.assertEqual(agent.questions, ["delete it", "yes"])


class Resilience(unittest.TestCase):
    def test_stt_failure_is_spoken_and_loop_continues(self):
        stt = FakeTranscriber(TranscriptionError("down"), ("hello", "en"))
        agent = FakeAgent("hi there")
        jarvis, speaker, *_ = make(conversation_audio(1.0, 1.0), stt, agent)
        jarvis.run()
        texts = [t for t, _ in speaker.said]
        self.assertIn("Sorry, I didn't catch that.", texts)
        self.assertEqual(agent.questions, ["hello"])

    def test_agent_failure_is_spoken(self):
        stt = FakeTranscriber(("hello", "en"))
        agent = FakeAgent(RuntimeError("model down"))
        jarvis, speaker, *_ = make(conversation_audio(1.0), stt, agent)
        jarvis.run()
        self.assertIn(("Sorry, something went wrong on my side.", "en"), speaker.said)

    def test_empty_transcript_is_ignored(self):
        stt = FakeTranscriber(("  ", "en"))
        agent = FakeAgent()
        jarvis, *_ = make(conversation_audio(1.0), stt, agent)
        jarvis.run()
        self.assertEqual(agent.questions, [])

    def test_chime_failure_does_not_stop_jarvis(self):
        def broken_play(samples, sr):
            raise OSError("no device")

        stt = FakeTranscriber(("hi", "en"))
        agent = FakeAgent("hello")
        speaker = FakeSpeaker()
        jarvis = JarvisAssistant(CFG, FakeSource(conversation_audio(1.0)), stt, agent, speaker,
                                 play=broken_play, output=lambda s: None)
        self.assertEqual(jarvis.run(), 1)
        self.assertEqual(agent.questions, ["hi"])


class TextMode(unittest.TestCase):
    def test_respond_without_audio(self):
        agent = FakeAgent("Hello Omar.")
        speaker = FakeSpeaker()
        jarvis = JarvisAssistant(CFG, None, None, agent, speaker, output=lambda s: None)
        self.assertTrue(jarvis.respond("hi"))
        self.assertFalse(jarvis.respond("goodbye"))
        self.assertEqual(agent.questions, ["hi"])

    def test_run_requires_a_source(self):
        jarvis = JarvisAssistant(CFG, None, None, FakeAgent(), FakeSpeaker(), output=lambda s: None)
        with self.assertRaises(RuntimeError):
            jarvis.run()


if __name__ == "__main__":
    unittest.main()
