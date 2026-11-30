import sounddevice as sd
import numpy as np
import soundfile as sf
from groq import Groq
from pathlib import Path
from helper import get_settings,logger

settings = get_settings()


def record_and_transcribe(folder_path: Path, 
                            i: int, 
                            stage="Voice recording",
                            model_name=settings.GROQ_VOICE_MODEL,
                            sample_rate: int = 16000) -> str:
    """
    بتسجل صوت من الميك (تبدأ فورًا، وتوقف لما تدوس Enter)،
    تحفظه كملف .wav، وترجع النص المستخرج منه عبر Whisper.
    """
    
    recorded_chunks=[]
    def callback(indata, frames, time, status):
        recorded_chunks.append(indata.copy())

    with sd.InputStream(samplerate=sample_rate, channels=1, callback=callback):
        input("اضغط Enter لبدء ايقاف التسجيل...")

    full_recording = np.concatenate(recorded_chunks) if recorded_chunks else np.empty(0, dtype=np.float32)

    if full_recording.size == 0:
        logger.warning(f"[{stage}] No audio was captured")
        return ""

    wav_name=f"recording{i}_user.wav"
    wav_path = folder_path / wav_name
    sf.write(wav_path, full_recording, sample_rate)
    # نبعت الملف لـ Whisper عبر Groq، ونرجع النص المستخرج
    client = Groq(api_key=settings.GROQ_API_KEY.get_secret_value())
    with open(wav_path, "rb") as f:
        transcription = client.audio.transcriptions.create(
            file=f,
            model=model_name,
        )
    logger.info(f"[{stage}] Model Run successfuly : {model_name} (Groq) ✅")
    logger.debug(f"x_groq['id']:\n**{getattr(transcription, 'x_groq', None)}**")

    #print(transcription)
    #print(type(transcription))
    return transcription.text


# if __name__ == "__main__":
#     # لازم تبعت user_id فعلي هنا وقت الاختبار (نفس الـ UUID الموجود في local_user.json)
#     text = record_and_transcribe(user_id="6d2d1401-a273-45fc-943a-56737c6433fb")
#     print("النص المستخرج:", text)