"""Text-to-speech behind a small interface with a fallback chain (research R4).

edge-tts (free neural voices) → Groq TTS → silent (the reply is always printed
by the assistant, so the user still sees it).
"""

from __future__ import annotations

import asyncio
import io
from typing import Callable, Protocol

import numpy as np

from helper import logger

Player = Callable[[np.ndarray, int], None]


class SpeechError(RuntimeError):
    pass


class Speaker(Protocol):
    def speak(self, text: str, language: str) -> None: ...


def decode_audio(data: bytes) -> tuple[np.ndarray, int]:
    """Decode MP3/WAV bytes with soundfile (libsndfile >= 1.1 reads MP3)."""
    import soundfile as sf

    samples, sample_rate = sf.read(io.BytesIO(data), dtype="float32")
    if samples.ndim > 1:
        samples = samples.mean(axis=1)
    return samples, int(sample_rate)


def split_voices(value: str) -> list[str]:
    """"a, b" -> ["a", "b"]: each language can list fallback voices."""
    return [v.strip() for v in (value or "").split(",") if v.strip()]


class EdgeSpeaker:
    """edge-tts with per-language voice fallback.

    Each language takes a comma-separated list of voices.  Voices are tried in
    order; a single voice gets ``attempts`` tries because the service drops
    connections now and then.
    """

    def __init__(self, voice_en: str, voice_ar: str, player: Player,
                 synthesize: Callable[[str, str], bytes] | None = None, attempts: int = 2):
        self.voices = {"en": split_voices(voice_en), "ar": split_voices(voice_ar)}
        self.player = player
        self.attempts = max(1, attempts)
        self._synthesize = synthesize or self._edge_synthesize

    def _plan(self, language: str) -> list[str]:
        voices = self.voices.get(language) or self.voices["en"]
        return voices * self.attempts if len(voices) == 1 else voices

    @staticmethod
    def _edge_synthesize(text: str, voice: str) -> bytes:
        import edge_tts

        async def run() -> bytes:
            chunks = []
            # The service sometimes drops a connection; keep timeouts short so
            # a retry (or the Groq fallback) happens quickly.
            communicate = edge_tts.Communicate(text, voice, connect_timeout=5, receive_timeout=15)
            async for chunk in communicate.stream():
                if chunk.get("type") == "audio":
                    chunks.append(chunk["data"])
            return b"".join(chunks)

        return asyncio.run(run())

    def speak(self, text: str, language: str) -> None:
        audio, error = b"", None
        for voice in self._plan(language):
            try:
                audio = self._synthesize(text, voice)
            except Exception as exc:  # transient service errors are common
                error = exc
                continue
            if audio:
                break
        if not audio:
            name = type(error).__name__ if error else "no audio"
            raise SpeechError(f"edge-tts failed: {name}") from error
        samples, sample_rate = decode_audio(audio)
        self.player(samples, sample_rate)


class GroqSpeaker:
    def __init__(self, api_key: str, model: str, voice: str, player: Player,
                 timeout: float = 30.0, client=None):
        self.model = model
        self.voice = voice
        self.player = player
        if client is None:
            from groq import Groq

            client = Groq(api_key=api_key, timeout=timeout, max_retries=1)
        self.client = client

    def speak(self, text: str, language: str) -> None:
        try:
            response = self.client.audio.speech.create(
                model=self.model, voice=self.voice, response_format="wav", input=text
            )
            audio = response.read()
        except Exception as exc:
            raise SpeechError(f"groq tts failed: {type(exc).__name__}") from exc
        samples, sample_rate = decode_audio(audio)
        self.player(samples, sample_rate)


class SilentSpeaker:
    """Last resort: the text was already printed, so just note it in the log."""

    def speak(self, text: str, language: str) -> None:
        logger.warning("[jarvis.tts] no voice available; reply shown as text only")


class FallbackSpeaker:
    def __init__(self, speakers: list[Speaker]):
        self.speakers = list(speakers) + [SilentSpeaker()]

    def speak(self, text: str, language: str) -> None:
        if not text or not text.strip():
            return
        for speaker in self.speakers:
            try:
                speaker.speak(text, language)
                return
            except Exception as exc:
                logger.warning("[jarvis.tts] %s failed: %s", type(speaker).__name__, exc)


def build_speaker(cfg, settings, player: Player | None, persona=None) -> FallbackSpeaker:
    """edge-tts (persona voices unless overridden) → Groq TTS → silent."""
    voice_en = cfg.voice_en or (persona.voice_en if persona else "en-GB-RyanNeural")
    voice_ar = cfg.voice_ar or (persona.voice_ar if persona else "ar-EG-SalmaNeural")
    speakers: list[Speaker] = []
    if player is not None:
        speakers.append(EdgeSpeaker(voice_en, voice_ar, player))
        model = getattr(settings, "GROQ_SOUND_SPEECH_MODEL", "")
        if model:
            try:
                speakers.append(GroqSpeaker(
                    api_key=settings.GROQ_API_KEY.get_secret_value(),
                    model=model,
                    voice=getattr(settings, "JARVIS_GROQ_TTS_VOICE", "abdullah"),
                    player=player,
                    timeout=float(getattr(settings, "MODEL_REQUEST_TIMEOUT", 30.0)),
                ))
            except Exception as exc:  # groq import/config problems must not stop Jarvis
                logger.warning("[jarvis.tts] Groq TTS unavailable: %s", type(exc).__name__)
    return FallbackSpeaker(speakers)
