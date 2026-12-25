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

    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    @property
    def fallback_models_list(self) -> list[str]:
        return [m.strip() for m in self.GROQ_FALLBACK_MODELS.split(",")]


@lru_cache(maxsize=1)
def get_settings():
    return Settings()