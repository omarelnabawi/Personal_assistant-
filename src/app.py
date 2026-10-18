from core import ask, finish_conversation, folder_path
from voice import record_and_transcribe, audio_to_speech


def next_turn_number() -> int:
    # بنعدّ ملفات المستخدم بس، عشان ملف الرد (response) ميضاعفش الرقم
    return len(list(folder_path.glob("recording*_user.wav"))) + 1


Q = input("Enter your question: ")
while Q != "exit":
    i = next_turn_number()

    if Q == "record":
        Q = record_and_transcribe(i=i, folder_path=folder_path)
        print("Voiceover:\n", Q)

    elif Q == "rec&res":
        user_text = record_and_transcribe(i=i, folder_path=folder_path)
        print("Voiceover:\n", user_text)
        agent_reply = ask(user_text)
        print("Answer:", agent_reply)
        audio_to_speech(i=i, folder_path=folder_path, prompt=agent_reply)
        Q = input("Enter your question: ")
        continue

    answer = ask(Q)
    print("Answer:", answer)
    Q = input("Enter your question: ")

finish_conversation()
