from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import SecretStr

# Absolute path so the app works regardless of the current working directory.
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


class Settings(BaseSettings):
    GROQ_API_KEY: SecretStr
    GOOGLE_API_KEY: SecretStr
    GROQ_FALLBACK_MODELS: str 
    GEMINI_FALLBACK_MODEL: str 
    Model_TEMPERATURE: float
    Model_MAX_TOKENS: int 
    Model_TOP_P: float 
    Model_FREQUENCY_PENALTY: float 
    Model_PRESENCE_PENALTY: float 
    MAX_MESSAGES: int
    KEEP_RECENT: int
    local_user: str 
    tavily_api_key: SecretStr
    GROQ_VOICE_MODEL:str
    GROQ_SOUND_SPEECH_MODEL:str
    MODEL_REQUEST_TIMEOUT: float = 60.0

    # ---- Jarvis ambient voice loop (feature 003). All optional. ----
    GROQ_VOICE_FALLBACK_MODEL: str = "whisper-large-v3-turbo"
    JARVIS_PERSONA: str = "salma"            # "salma" | "jarvis" (feature 004)
    JARVIS_NAME: str | None = None           # None = the persona's name
    JARVIS_VOICE_EN: str | None = None       # None = the persona's voices
    JARVIS_VOICE_AR: str | None = None
    JARVIS_WAKE_WORD: bool = True            # also wake on "سلمى" (offline, feature 005)
    JARVIS_WAKE_WORDS: str = "salma"   # what the offline model hears for سلمى
    JARVIS_WAKE_WORD_THRESHOLD: float = 0.7
    JARVIS_WAKE_WORD_MODEL: str | None = None  # folder of a Vosk model; None = auto-download
    JARVIS_CHECKINS: bool | None = None      # None = on for salma, off for jarvis
    JARVIS_CHECKIN_MINUTES: float = 30.0
    JARVIS_CHECKIN_JITTER_MINUTES: float = 5.0
    JARVIS_CHECKIN_MAX_MINUTES: float = 120.0
    JARVIS_QUIET_HOURS: str = "01:00-09:00"  # "off" to allow check-ins at any time
    JARVIS_GROQ_TTS_VOICE: str = "abdullah"
    JARVIS_FOLLOW_UP_SECONDS: float = 8.0
    JARVIS_LISTEN_TIMEOUT_SECONDS: float = 6.0
    JARVIS_END_SILENCE_MS: int = 900
    JARVIS_MAX_UTTERANCE_SECONDS: float = 20.0
    JARVIS_CLAP_MIN_PEAK: float = 0.05
    JARVIS_CLAP_ONSET_RATIO: float = 6.0
    JARVIS_CLAP_MIN_FLATNESS: float = 0.25
    JARVIS_INPUT_DEVICE: str | None = None
    JARVIS_OUTPUT_DEVICE: str | None = None
    JARVIS_CHIMES: bool = True

    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    @property
    def fallback_models_list(self) -> list[str]:
        return [m.strip() for m in self.GROQ_FALLBACK_MODELS.split(",")]


@lru_cache(maxsize=1)
def get_settings():
    return Settings()