"""Energy-based end-of-speech detection (research R2)."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Iterable

import numpy as np

from .config import JarvisConfig
from .dsp import rms


@dataclass(frozen=True)
class Utterance:
    samples: np.ndarray
    sample_rate: int
    reason: str  # "silence" | "max_length" | "end_of_stream"

    @property
    def duration_s(self) -> float:
        return self.samples.size / float(self.sample_rate)


class EndpointDetector:
    def __init__(self, cfg: JarvisConfig, initial_floor: float | None = None):
        self.cfg = cfg
        self.noise_floor = initial_floor if initial_floor else cfg.vad_min_level / 2

    @property
    def threshold(self) -> float:
        return max(self.cfg.vad_min_level, self.noise_floor * self.cfg.vad_speech_ratio)

    def capture(self, frames: Iterable[np.ndarray], start_timeout_s: float) -> Utterance | None:
        """Read frames until one utterance is complete.

        Returns ``None`` when nobody speaks within ``start_timeout_s``.
        """
        cfg = self.cfg
        frame_ms = cfg.frame_ms
        preroll: deque[np.ndarray] = deque(maxlen=max(1, cfg.vad_preroll_ms // frame_ms))
        collected: list[np.ndarray] = []
        waited_ms = 0
        speech_ms = 0
        silence_ms = 0
        total_ms = 0
        in_speech = False

        for frame in frames:
            level = rms(frame)
            loud = level >= self.threshold

            if not in_speech:
                waited_ms += frame_ms
                if loud:
                    in_speech = True
                    collected = list(preroll) + [frame]
                    speech_ms, silence_ms, total_ms = frame_ms, 0, frame_ms
                else:
                    preroll.append(frame)
                    alpha = 0.3 if level < self.noise_floor else 0.02
                    self.noise_floor += alpha * (level - self.noise_floor)
                    if waited_ms >= start_timeout_s * 1000:
                        return None
                continue

            collected.append(frame)
            total_ms += frame_ms
            if loud:
                speech_ms += frame_ms
                silence_ms = 0
            else:
                silence_ms += frame_ms

            if silence_ms >= cfg.vad_end_silence_ms:
                if speech_ms >= cfg.vad_min_speech_ms:
                    return self._utterance(collected, "silence")
                # A cough or a knock: drop it and keep waiting.
                in_speech = False
                preroll.clear()
                collected = []
                if waited_ms >= start_timeout_s * 1000:
                    return None
            elif total_ms >= cfg.vad_max_utterance_s * 1000:
                return self._utterance(collected, "max_length")

        if in_speech and speech_ms >= cfg.vad_min_speech_ms:
            return self._utterance(collected, "end_of_stream")
        return None

    def _utterance(self, frames: list[np.ndarray], reason: str) -> Utterance:
        return Utterance(np.concatenate(frames).astype(np.float32), self.cfg.sample_rate, reason)
