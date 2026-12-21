"""Configuration for the Jarvis voice loop.

Every field has a default so the loop can be built in tests without a
``Settings`` object; ``from_settings`` maps the optional ``JARVIS_*`` values.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class JarvisConfig:
    name: str = "Jarvis"
    owner_name: str = ""

    # Audio framing
    sample_rate: int = 16000
    frame_ms: int = 20

    # Clap detector (see research R1)
    clap_min_peak: float = 0.05
    clap_onset_ratio: float = 6.0
    clap_min_flatness: float = 0.25
    clap_max_ms: int = 120
    clap_release_ratio: float = 0.25
    clap_refractory_ms: int = 100
    clap_min_gap_s: float = 0.15
    clap_max_gap_s: float = 0.8
    clap_cooldown_s: float = 1.5

    # Endpointing (see research R2)
    vad_speech_ratio: float = 3.0
    vad_min_level: float = 0.01
    vad_min_speech_ms: int = 200
    vad_end_silence_ms: int = 900
    vad_max_utterance_s: float = 20.0
    vad_preroll_ms: int = 300

    # Conversation flow
    listen_timeout_s: float = 6.0
    follow_up_s: float = 8.0
    chimes: bool = True

    # Voices
    # Comma-separated: first voice is preferred, the rest are fallbacks.
    voice_en: str = "en-GB-RyanNeural,en-US-GuyNeural"
    voice_ar: str = "ar-EG-SalmaNeural,ar-EG-ShakirNeural"

    @property
    def frame_len(self) -> int:
        return int(self.sample_rate * self.frame_ms / 1000)

    @property
    def frame_s(self) -> float:
        return self.frame_ms / 1000.0

    @classmethod
    def from_settings(cls, settings, owner_name: str = "") -> "JarvisConfig":
        def get(name, default):
            value = getattr(settings, name, None)
            return default if value is None else value

        base = cls()
        return cls(
            name=get("JARVIS_NAME", base.name),
            owner_name=owner_name,
            clap_min_peak=float(get("JARVIS_CLAP_MIN_PEAK", base.clap_min_peak)),
            clap_onset_ratio=float(get("JARVIS_CLAP_ONSET_RATIO", base.clap_onset_ratio)),
            clap_min_flatness=float(get("JARVIS_CLAP_MIN_FLATNESS", base.clap_min_flatness)),
            vad_end_silence_ms=int(get("JARVIS_END_SILENCE_MS", base.vad_end_silence_ms)),
            vad_max_utterance_s=float(get("JARVIS_MAX_UTTERANCE_SECONDS", base.vad_max_utterance_s)),
            listen_timeout_s=float(get("JARVIS_LISTEN_TIMEOUT_SECONDS", base.listen_timeout_s)),
            follow_up_s=float(get("JARVIS_FOLLOW_UP_SECONDS", base.follow_up_s)),
            chimes=bool(get("JARVIS_CHIMES", base.chimes)),
            voice_en=get("JARVIS_VOICE_EN", base.voice_en),
            voice_ar=get("JARVIS_VOICE_AR", base.voice_ar),
        )
