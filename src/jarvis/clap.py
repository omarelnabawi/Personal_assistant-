"""Local double-clap detector (research R1).

Feed it fixed-size frames; it returns a ``WakeEvent`` when two claps arrive
with a gap inside ``[clap_min_gap_s, clap_max_gap_s]``.  It keeps no audio:
only a handful of numbers about the last frames (Principle VIII).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np

from .config import JarvisConfig
from .dsp import rms, spectral_flatness


@dataclass(frozen=True)
class WakeEvent:
    time_s: float
    source: str
    peak: float


@dataclass(frozen=True)
class Clap:
    time_s: float
    peak: float
    flatness: float


@dataclass
class _Candidate:
    start_s: float
    peak: float
    flatness: float
    frames: int = 1


class ClapDetector:
    def __init__(self, cfg: JarvisConfig, on_clap: Callable[[Clap], None] | None = None):
        self.cfg = cfg
        self.on_clap = on_clap
        self.noise_floor = cfg.vad_min_level / 2
        self.reset()

    def reset(self) -> None:
        """Forget any half-detected pattern (called after waking up)."""
        self._frame_index = 0
        self._candidate: _Candidate | None = None
        self._prev_loud = False
        self._refractory_until = 0.0
        self._first_clap_s: float | None = None
        self._cooldown_until = 0.0
        self.last_level = 0.0

    @property
    def threshold(self) -> float:
        return max(self.cfg.clap_min_peak, self.noise_floor * self.cfg.clap_onset_ratio)

    def _update_floor(self, level: float) -> None:
        # Fast down, slow up: the floor follows quiet rooms quickly but is
        # not dragged up by a few seconds of talking.
        alpha = 0.3 if level < self.noise_floor else 0.01
        self.noise_floor += alpha * (level - self.noise_floor)
        self.noise_floor = max(self.noise_floor, 1e-5)

    def process(self, frame: np.ndarray) -> WakeEvent | None:
        cfg = self.cfg
        now = self._frame_index * cfg.frame_s
        self._frame_index += 1
        level = rms(frame)
        self.last_level = level
        threshold = self.threshold
        loud = level >= threshold
        event = None

        cand = self._candidate
        if cand is not None:
            if level <= cand.peak * cfg.clap_release_ratio:
                self._candidate = None
                self._refractory_until = now + cfg.clap_refractory_ms / 1000.0
                if cand.flatness >= cfg.clap_min_flatness:
                    event = self._register(Clap(cand.start_s, cand.peak, cand.flatness))
            else:
                cand.frames += 1
                if level > cand.peak:
                    cand.peak = level
                    cand.flatness = spectral_flatness(frame)
                if cand.frames * cfg.frame_ms > cfg.clap_max_ms:
                    # Too long to be a clap (speech, music, a held note).
                    self._candidate = None
                    self._first_clap_s = None
        elif loud and not self._prev_loud and now >= self._refractory_until:
            self._candidate = _Candidate(now, level, spectral_flatness(frame))
        elif not loud:
            self._update_floor(level)

        self._prev_loud = loud
        return event

    def _register(self, clap: Clap) -> WakeEvent | None:
        cfg = self.cfg
        if self.on_clap is not None:
            self.on_clap(clap)
        if clap.time_s < self._cooldown_until:
            return None
        first = self._first_clap_s
        if first is not None:
            gap = clap.time_s - first
            if gap < cfg.clap_min_gap_s:
                return None  # echo / flam: keep waiting for the real second clap
            if gap <= cfg.clap_max_gap_s:
                self._first_clap_s = None
                self._cooldown_until = clap.time_s + cfg.clap_cooldown_s
                return WakeEvent(time_s=clap.time_s, source="clap", peak=clap.peak)
        self._first_clap_s = clap.time_s
        return None
