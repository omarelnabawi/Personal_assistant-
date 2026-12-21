"""Feature 003: end-of-speech detection (FR-005)."""

import sys
import unittest
from pathlib import Path

import numpy as np

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "src"))
sys.path.insert(0, str(TESTS))

import jarvis_signals as sig  # noqa: E402
from jarvis.config import JarvisConfig  # noqa: E402
from jarvis.dsp import iter_frames  # noqa: E402
from jarvis.vad import EndpointDetector  # noqa: E402

CFG = JarvisConfig()


def capture(signal, timeout=5.0, cfg=CFG):
    frames = iter_frames(signal, cfg.frame_len)
    return EndpointDetector(cfg).capture(frames, start_timeout_s=timeout), frames


class Endpointing(unittest.TestCase):
    def test_ends_after_trailing_silence(self):
        s = np.concatenate([sig.silence(0.5), sig.speech_like(2.0), sig.silence(3)])
        utt, rest = capture(s)
        self.assertEqual(utt.reason, "silence")
        # speech + end silence (0.9 s) + preroll (0.3 s), roughly
        self.assertAlmostEqual(utt.duration_s, 2.0 + 0.9 + 0.3, delta=0.35)
        self.assertGreater(len(list(rest)), 0, "must stop reading once the utterance ends")

    def test_keeps_preroll_so_first_syllable_is_not_cut(self):
        s = np.concatenate([sig.silence(1.0), sig.speech_like(1.0), sig.silence(2)])
        utt, _ = capture(s)
        self.assertLess(np.abs(utt.samples[: int(0.1 * sig.SR)]).max(), 0.05)

    def test_short_pauses_inside_a_sentence_do_not_end_it(self):
        s = np.concatenate([
            sig.silence(0.3), sig.speech_like(1.0), sig.silence(0.5), sig.speech_like(1.0), sig.silence(2)
        ])
        utt, _ = capture(s)
        self.assertGreater(utt.duration_s, 2.4)

    def test_timeout_when_nobody_speaks(self):
        utt, _ = capture(sig.silence(10), timeout=2.0)
        self.assertIsNone(utt)

    def test_timeout_reads_only_the_window(self):
        frames = iter_frames(sig.silence(10), CFG.frame_len)
        EndpointDetector(CFG).capture(frames, start_timeout_s=2.0)
        remaining = len(list(frames)) * CFG.frame_s
        self.assertAlmostEqual(remaining, 8.0, delta=0.1)

    def test_max_length_cap(self):
        cfg = JarvisConfig(vad_max_utterance_s=3.0)
        s = np.concatenate([sig.silence(0.3), sig.speech_like(6.0)])
        utt, _ = capture(s, cfg=cfg)
        self.assertEqual(utt.reason, "max_length")
        self.assertLessEqual(utt.duration_s, 3.0 + 0.35)

    def test_a_cough_is_ignored(self):
        cough = sig.clap(0.5, decay_s=0.03)  # < min_speech_ms of loud frames
        s = np.concatenate([sig.silence(0.5), cough, sig.silence(1.5), sig.speech_like(1.5), sig.silence(2)])
        utt, _ = capture(s, timeout=6)
        self.assertIsNotNone(utt)
        self.assertGreater(utt.duration_s, 1.5)

    def test_end_of_stream_returns_what_was_heard(self):
        s = np.concatenate([sig.silence(0.3), sig.speech_like(1.0)])
        utt, _ = capture(s)
        self.assertEqual(utt.reason, "end_of_stream")

    def test_initial_floor_from_clap_detector_is_used(self):
        detector = EndpointDetector(CFG, initial_floor=0.02)
        self.assertAlmostEqual(detector.threshold, 0.06)


if __name__ == "__main__":
    unittest.main()
