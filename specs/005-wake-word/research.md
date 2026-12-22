# Research — 005 wake word

Test audio: edge-tts voices (Salma, Shakir, Ava, Jenny, Ryan) at different volumes. The audio was
resampled to 16 kHz and fed in 20 ms frames, as the live mic is.

## R1 — Engine

| Option | Result |
|---|---|
| openWakeWord | Only stock English names ("hey jarvis"…). "Salma" would need a trained model → later. |
| Porcupine | Custom words need an account key and the free tier limits use → rejected. |
| Whisper on every sound | Sends audio to the cloud while sleeping → violates Principle VIII. |
| **Vosk small-en + grammar** | Offline, any word, 40 MB, ~3 % of one core → **chosen**. |

## R2 — Grammar

Adding distractor words ("salmon", "selma", "thelma"…) to the grammar made it **miss** Arabic "سلمى":
the recogniser chose the distractor instead. The minimal grammar `["salma", "[unk]"]` was best.

## R3 — Final evaluation (threshold 0.7, minimal grammar)

| | Count | Notes |
|---|---|---|
| True positive | 9 | "سلمى" in several voices, quiet, inside sentences, "Salma", "Hey Salma" |
| False negative | 0 | |
| False positive | 2 | "سلمان راح الشغل", "Thelma and Louise" |
| True negative | 10 | ordinary Arabic and English sentences |

CPU about 3 % of one core (WSL2, 20 ms frames). "يا سلمى" was missed in the earlier grammar tests;
re-check it live (T008).
