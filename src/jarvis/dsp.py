"""Small signal-processing helpers (NumPy only, no audio hardware)."""

from __future__ import annotations

import numpy as np


def to_mono_float32(samples) -> np.ndarray:
    """Return a 1-D float32 array in [-1, 1] from mono or multi-channel input."""
    arr = np.asarray(samples)
    if arr.ndim > 1:
        arr = arr.mean(axis=1)
    if np.issubdtype(arr.dtype, np.integer):
        arr = arr.astype(np.float32) / float(np.iinfo(arr.dtype).max)
    return arr.astype(np.float32, copy=False)


def rms(frame: np.ndarray) -> float:
    if frame.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(frame, dtype=np.float64))))


def spectral_flatness(frame: np.ndarray) -> float:
    """Geometric / arithmetic mean of the power spectrum (0 = tonal, ~0.56 = white noise)."""
    if frame.size < 8:
        return 0.0
    window = np.hanning(frame.size)
    power = np.abs(np.fft.rfft(frame.astype(np.float64) * window))[1:] ** 2 + 1e-18
    return float(np.exp(np.mean(np.log(power))) / np.mean(power))


def iter_frames(signal: np.ndarray, frame_len: int):
    """Split a signal into fixed-size frames, zero-padding the last one."""
    signal = to_mono_float32(signal)
    for start in range(0, signal.size, frame_len):
        frame = signal[start:start + frame_len]
        if frame.size < frame_len:
            frame = np.pad(frame, (0, frame_len - frame.size))
        yield frame


def _note(freq: float, duration_s: float, sample_rate: int, amp: float) -> np.ndarray:
    t = np.arange(int(duration_s * sample_rate)) / sample_rate
    tone = np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(4 * np.pi * freq * t)
    env = np.minimum(1.0, t / 0.01) * np.exp(-t / (duration_s * 0.6))
    return (amp * tone * env).astype(np.float32)


def chime(kind: str, sample_rate: int = 16000, amp: float = 0.25) -> np.ndarray:
    """A short two-note chime: rising for "wake", falling for "sleep"."""
    notes = {"wake": (660.0, 990.0), "sleep": (880.0, 587.0)}.get(kind, (740.0, 740.0))
    gap = np.zeros(int(0.03 * sample_rate), dtype=np.float32)
    return np.concatenate([
        _note(notes[0], 0.12, sample_rate, amp), gap, _note(notes[1], 0.18, sample_rate, amp)
    ])
