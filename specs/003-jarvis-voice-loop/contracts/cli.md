# Contract: `src/jarvis_app.py` command line

```
python src/jarvis_app.py [--calibrate | --text | --list-devices] [--once] [--mute-voice]
                         [--input-device DEV] [--output-device DEV]
```

| Flag | Behaviour | Exit code |
|---|---|---|
| (none) | Loads profile (asks name once), opens mic, prints "Jarvis is asleep. Clap twice…", runs until Ctrl+C | 0; 1 if the mic can't open |
| `--calibrate` | No agent, no network. Prints `level / floor / threshold` 4×/s and `CLAP t=… peak=… flatness=…` per clap, `*** DOUBLE CLAP -> wake ***` per pattern | 0; 1 if the mic can't open |
| `--text` | Type questions; replies printed and spoken when audio output works; `exit` or a goodbye phrase quits | 0 |
| `--list-devices` | Prints sounddevice's device table | 0; 1 without PortAudio |
| `--once` | Exit after the first wake cycle | — |
| `--mute-voice` | Never open audio output; replies printed only | — |
| `--input-device` / `--output-device` | Index or name; override `JARVIS_INPUT_DEVICE` / `JARVIS_OUTPUT_DEVICE` | — |

Console lines during a conversation:

```
Jarvis: Yes, Omar?
You: what's the weather in Cairo
Jarvis: It's 21 degrees and clear in Cairo right now.
```

On exit (Ctrl+C, `--once`, `exit`) the app always runs `core.finish_conversation()` so long-term
memory is saved, like `src/app.py`.

Pending file actions print the same confirmation card as `src/app.py` and require typing
`confirm` or `cancel`.
