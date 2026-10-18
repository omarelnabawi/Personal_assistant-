import sounddevice as sd
import numpy as np
import soundfile as sf
from pathlib import Path
from groq import Groq

from helper import get_settings,logger

settings = get_settings()


def VAD(
        stage="VAD",
        sample_rate: int = 16000):
    def callback(indata, frames, time, status):
        rms=np.sqrt(np.mean(indata**2))
        print(f"{rms:.4f}")

    with sd.InputStream(samplerate=sample_rate, channels=1, callback=callback):
        sd.sleep(10000)

if __name__ == "__main__":
    VAD()
