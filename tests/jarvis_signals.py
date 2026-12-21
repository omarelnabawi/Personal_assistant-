"""Synthetic audio for Jarvis tests: no microphone, deterministic (seeded)."""

import numpy as np

SR = 16000


def rng(seed=0):
    return np.random.default_rng(seed)


def silence(seconds, noise_rms=0.003, seed=0):
    n = int(seconds * SR)
    return (rng(seed).standard_normal(n) * noise_rms).astype(np.float32)


def clap(amp=0.6, seed=1, decay_s=0.012, length_s=0.1):
    t = np.arange(int(length_s * SR)) / SR
    burst = rng(seed).standard_normal(t.size) * np.exp(-t / decay_s)
    burst /= np.max(np.abs(burst))
    return (amp * burst).astype(np.float32)


def speech_like(seconds, amp=0.3, f0=130.0, seed=2, syllable_hz=4.0):
    """Harmonic 'voice' with formant-ish weights and syllable amplitude modulation."""
    t = np.arange(int(seconds * SR)) / SR
    r = rng(seed)
    jitter = 1 + 0.02 * np.sin(2 * np.pi * 3 * t)
    voice = np.zeros_like(t)
    for k in range(1, 25):
        weight = np.exp(-((k * f0 - 600) / 500) ** 2) + 0.6 * np.exp(-((k * f0 - 1800) / 600) ** 2) + 0.05
        voice += weight * np.sin(2 * np.pi * k * f0 * jitter * t + r.uniform(0, 2 * np.pi))
    envelope = np.sin(np.pi * syllable_hz * t) ** 2
    voice = voice / np.max(np.abs(voice)) * envelope
    return (amp * voice + r.standard_normal(t.size) * 0.002).astype(np.float32)


def tone(seconds, freq=440.0, amp=0.4):
    t = np.arange(int(seconds * SR)) / SR
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def chord(seconds, amp=0.4):
    t = np.arange(int(seconds * SR)) / SR
    notes = [261.6, 329.6, 392.0, 523.3]
    out = sum(np.sin(2 * np.pi * f * t) for f in notes)
    beat = 0.5 + 0.5 * (np.sin(2 * np.pi * 2 * t) > 0)  # on/off "drum-less" rhythm
    return (amp * out / len(notes) * beat).astype(np.float32)


def thump(amp=0.7, length_s=0.15):
    """Low-frequency knock (door, desk): impulsive but tonal, not a clap."""
    t = np.arange(int(length_s * SR)) / SR
    return (amp * np.sin(2 * np.pi * 70 * t) * np.exp(-t / 0.03)).astype(np.float32)


def place(base, event, at_s):
    out = base.copy()
    start = int(at_s * SR)
    end = min(out.size, start + event.size)
    out[start:end] += event[: end - start]
    return out


def double_clap(gap_s=0.35, amp=0.6, lead_s=1.0, tail_s=1.0, noise_rms=0.003, seed=0):
    base = silence(lead_s + gap_s + tail_s, noise_rms, seed)
    base = place(base, clap(amp, seed=seed + 11), lead_s)
    return place(base, clap(amp, seed=seed + 12), lead_s + gap_s)
