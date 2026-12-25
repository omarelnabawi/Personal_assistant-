from groq import Groq
from pathlib import Path
import soundfile as sf
import sounddevice as sd

#-----------------------------------

from helper import get_settings, logger

#-----------------------------------

settings = get_settings()

#-----------------------------------


def audio_to_speech(folder_path: Path,
                    prompt: str,
                    i: int,
                    model_name=settings.GROQ_SOUND_SPEECH_MODEL,
                    voice="abdullah",
                    stage="Voice Speech"
                    ):
    wav_name = f"recording{i}_response.wav"
    speech_file_path = folder_path / wav_name

    client = Groq(api_key=settings.GROQ_API_KEY.get_secret_value())

    response = client.audio.speech.create(
        model=model_name,
        voice=voice,
        response_format="wav",
        input=prompt,
    )
    response.write_to_file(speech_file_path)
    data, sample_rate = sf.read(speech_file_path)
    sd.play(data, samplerate=sample_rate)
    sd.wait()
    logger.info(f"[{stage}] Stage Run successfuly : {model_name} (Groq) ✅")

    return response


if __name__ == "__main__":
    folder = Path(__file__).resolve().parent.parent / "data" / "chats_sounds" / "manual"
    folder.mkdir(parents=True, exist_ok=True)
    audio_to_speech(
        folder_path=folder,
        prompt="انا اسمى عمر أشرف محمد النبوي ",
        i=1,
    )
