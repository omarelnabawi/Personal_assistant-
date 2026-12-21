"""Feature 003: double-clap wake detection (FR-001, FR-002, SC-001, SC-002)."""

import sys
import unittest
from pathlib import Path

import numpy as np

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "src"))
sys.path.insert(0, str(TESTS))

import jarvis_signals as sig  # noqa: E402
from jarvis.clap import ClapDetector  # noqa: E402
from jarvis.config import JarvisConfig  # noqa: E402
from jarvis.dsp import iter_frames, spectral_flatness  # noqa: E402

CFG = JarvisConfig()


def wake_events(signal, cfg=CFG, claps=None):
    detector = ClapDetector(cfg, on_clap=claps.append if claps is not None else None)
    return [e for f in iter_frames(signal, cfg.frame_len) if (e := detector.process(f))]


def surrounded(x, noise=0.003):
    return np.concatenate([sig.silence(1, noise), x, sig.silence(1, noise, seed=9)])


class DoubleClapDetected(unittest.TestCase):
    def test_gaps_amplitudes_and_quiet_noise(self):
        # SC-001: amplitudes 0.3-0.9, gaps 0.2-0.7 s, background noise up to 0.01 RMS
        for noise in (0.003, 0.01):
            for gap in (0.2, 0.35, 0.5, 0.7):
                for amp in (0.3, 0.6, 0.9):
                    for seed in range(3):
                        with self.subTest(noise=noise, gap=gap, amp=amp, seed=seed):
                            s = sig.double_clap(gap, amp, noise_rms=noise, seed=seed)
                            self.assertEqual(len(wake_events(s)), 1)

    def test_loud_claps_in_noisy_room(self):
        for gap in (0.25, 0.6):
            s = sig.double_clap(gap, 0.7, noise_rms=0.02, seed=4)
            self.assertEqual(len(wake_events(s)), 1)

    def test_event_reports_clap_source_and_time(self):
        (event,) = wake_events(sig.double_clap(0.4, 0.6, lead_s=1.0))
        self.assertEqual(event.source, "clap")
        self.assertAlmostEqual(event.time_s, 1.4, delta=0.05)
        self.assertGreater(event.peak, CFG.clap_min_peak)

    def test_triple_clap_wakes_once(self):
        s = sig.silence(4)
        for i, t in enumerate((1.0, 1.3, 1.6)):
            s = sig.place(s, sig.clap(seed=30 + i), t)
        self.assertEqual(len(wake_events(s)), 1)

    def test_two_separate_double_claps_wake_twice(self):
        s = sig.silence(6)
        for i, t in enumerate((1.0, 1.3, 4.0, 4.3)):
            s = sig.place(s, sig.clap(seed=40 + i), t)
        self.assertEqual(len(wake_events(s)), 2)


class NotAWake(unittest.TestCase):
    def test_single_clap(self):
        claps = []
        self.assertEqual(wake_events(sig.place(sig.silence(3), sig.clap(), 1.0), claps=claps), [])
        self.assertEqual(len(claps), 1)

    def test_claps_too_far_apart(self):
        self.assertEqual(wake_events(sig.double_clap(gap_s=1.2)), [])

    def test_echo_closer_than_min_gap_is_not_a_second_clap(self):
        self.assertEqual(wake_events(sig.double_clap(gap_s=0.1)), [])

    def test_speech_tones_music_and_knocks(self):
        # SC-002
        cases = {
            "speech": sig.speech_like(4),
            "loud fast speech": sig.speech_like(4, amp=0.8, syllable_hz=6),
            "high voice": sig.speech_like(4, f0=220, seed=5),
            "tone": sig.tone(2),
            "chord rhythm": sig.chord(4),
            "double knock": sig.place(sig.place(sig.silence(1), sig.thump(), 0.2), sig.thump(), 0.6),
        }
        for name, x in cases.items():
            for noise in (0.003, 0.02):
                with self.subTest(case=name, noise=noise):
                    self.assertEqual(wake_events(surrounded(x, noise)), [])

    def test_sustained_noise_burst_is_too_long_for_a_clap(self):
        burst = sig.rng(7).standard_normal(int(0.4 * sig.SR)).astype(np.float32) * 0.3
        twice = np.concatenate([burst, sig.silence(0.3), burst])
        self.assertEqual(wake_events(surrounded(twice)), [])


class DetectorState(unittest.TestCase):
    def test_noise_floor_tracks_room_level(self):
        detector = ClapDetector(CFG)
        for f in iter_frames(sig.silence(2, 0.01), CFG.frame_len):
            detector.process(f)
        self.assertAlmostEqual(detector.noise_floor, 0.01, delta=0.004)

    def test_reset_forgets_first_clap(self):
        detector = ClapDetector(CFG)
        s = sig.place(sig.silence(1.2), sig.clap(), 1.0)
        for f in iter_frames(s, CFG.frame_len):
            detector.process(f)
        detector.reset()
        second = sig.place(sig.silence(1), sig.clap(seed=3), 0.1)
        self.assertEqual([e for f in iter_frames(second, CFG.frame_len) if detector.process(f)], [])

    def test_flatness_separates_noise_from_voice(self):
        self.assertGreater(spectral_flatness(sig.clap()[:320]), 0.3)
        self.assertLess(spectral_flatness(sig.speech_like(1)[2000:2320]), 0.05)

    def test_detector_keeps_no_audio(self):
        # Principle VIII: only scalar state, never sample buffers.
        detector = ClapDetector(CFG)
        for f in iter_frames(sig.double_clap(), CFG.frame_len):
            detector.process(f)
        for value in vars(detector).values():
            self.assertNotIsInstance(value, np.ndarray)


if __name__ == "__main__":
    unittest.main()
