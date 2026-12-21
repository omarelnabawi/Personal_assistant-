"""Speech-to-text behind a small interface (research R3).

Audio is uploaded from memory; nothing is written to disk (Principle VIII).
"""

from __future__ import annotations

import io
import time
import wave
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from helper import logger

from .text import detect_language, normalize_language

# Whisper treats the prompt as "previous speech", so example sentences in the
# dialect work far better than an instruction (measured 2026-12-22, see
# specs/003-jarvis-voice-loop/research.md R3).  Mixed so English is not hurt.
DEFAULT_PROMPT = (
    "أيوه يا جارفيس، الساعة كام دلوقتي؟ افتح لي المتصفح لو سمحت. "
    "Jarvis, what's on my calendar today?"
)


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str  # "ar" | "en"
    provider: str
    latency_s: float


class TranscriptionError(RuntimeError):
    pass


class Transcriber(Protocol):
    def transcribe(self, samples: np.ndarray, sample_rate: int) -> Transcript: ...


def to_wav_bytes(samples: np.ndarray, sample_rate: int) -> bytes:
    """Encode float samples as a 16-bit mono WAV in memory (stdlib only)."""
    pcm = np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0)
    pcm16 = (pcm * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm16.tobytes())
    return buf.getvalue()


class GroqTranscriber:
    """Groq Whisper with a model fallback chain."""

    def __init__(self, api_key: str, models: list[str], timeout: float = 30.0,
                 client=None, prompt: str = DEFAULT_PROMPT):
        self.models = [m for m in models if m]
        self.prompt = prompt
        if client is None:
            from groq import Groq

            client = Groq(api_key=api_key, timeout=timeout, max_retries=1)
        self.client = client

    def transcribe(self, samples: np.ndarray, sample_rate: int) -> Transcript:
        wav = to_wav_bytes(samples, sample_rate)
        last_error: Exception | None = None
        for model in self.models:
            started = time.monotonic()
            try:
                result = self.client.audio.transcriptions.create(
                    file=("utterance.wav", wav),
                    model=model,
                    response_format="verbose_json",
                    prompt=self.prompt,
                    temperature=0.0,
                )
            except Exception as exc:  # provider errors vary; never crash the loop
                last_error = exc
                logger.warning("[jarvis.stt] %s failed: %s", model, type(exc).__name__)
                continue
            text = (getattr(result, "text", "") or "").strip()
            language = normalize_language(getattr(result, "language", None)) or detect_language(text)
            latency = time.monotonic() - started
            logger.info("[jarvis.stt] %s ok in %.2fs (%s)", model, latency, language)
            return Transcript(text=text, language=language, provider=f"groq:{model}", latency_s=latency)
        raise TranscriptionError("all speech-to-text models failed") from last_error


def build_transcriber(settings) -> GroqTranscriber:
    return GroqTranscriber(
        api_key=settings.GROQ_API_KEY.get_secret_value(),
        models=[settings.GROQ_VOICE_MODEL, getattr(settings, "GROQ_VOICE_FALLBACK_MODEL", "")],
        timeout=float(getattr(settings, "MODEL_REQUEST_TIMEOUT", 30.0)),
    )
