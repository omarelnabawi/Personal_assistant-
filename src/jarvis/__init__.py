"""Jarvis: clap-to-wake ambient voice loop (feature 003).

Only light, hardware-free modules are imported here; microphone, speakers,
edge-tts and Groq are loaded lazily by the adapters that need them (FR-018).
"""

from .assistant import AgentReply, CoreAgent, JarvisAssistant, JarvisState
from .clap import ClapDetector, WakeEvent
from .config import JarvisConfig
from .vad import EndpointDetector, Utterance

__all__ = [
    "AgentReply",
    "ClapDetector",
    "CoreAgent",
    "EndpointDetector",
    "JarvisAssistant",
    "JarvisConfig",
    "JarvisState",
    "Utterance",
    "WakeEvent",
]
