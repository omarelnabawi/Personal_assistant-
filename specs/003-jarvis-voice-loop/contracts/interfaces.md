# Contract: Jarvis internal interfaces

These protocols are the swap points (Principle VI). Tests implement them with fakes.

## AudioSource

```python
class AudioSource(Protocol):
    def frames(self) -> Iterator[np.ndarray]: ...  # float32 mono, cfg.frame_len samples each
    def flush(self) -> None: ...                    # drop everything buffered (half-duplex)
```

- `frames()` may be called many times; all calls read from the same underlying stream.
- Implementation: `jarvis.audio_io.MicSource` (sounddevice, bounded queue of 500 frames ≈ 10 s,
  oldest dropped when full). Nothing is written to disk.

## Transcriber

```python
class Transcriber(Protocol):
    def transcribe(self, samples: np.ndarray, sample_rate: int) -> Transcript: ...
```

- Raises `TranscriptionError` when every model fails. Must not log transcript text.
- Implementation: `jarvis.stt.GroqTranscriber` — in-memory WAV, `verbose_json`, model chain
  `[GROQ_VOICE_MODEL, GROQ_VOICE_FALLBACK_MODEL]`, client timeout `MODEL_REQUEST_TIMEOUT`.

## Speaker

```python
class Speaker(Protocol):
    def speak(self, text: str, language: str) -> None: ...  # language: "ar" | "en"
```

- Raises `SpeechError` on failure. `FallbackSpeaker` never raises.
- Chain built by `build_speaker()`: `EdgeSpeaker` (2 attempts) → `GroqSpeaker` → `SilentSpeaker`.
  Without an audio output device the chain is only `SilentSpeaker` (text stays on screen).

## Agent

```python
class Agent(Protocol):
    def ask(self, text: str) -> AgentReply: ...
```

- Implementation: `CoreAgent` → `core.ask_detailed(text)`. Conversation state, tools, memory and
  confirmations are owned by `core`; Jarvis never calls `core.confirm_action` itself.

## Confirmation handler

`Callable[[list[dict]], None]` — receives `pending_actions` unchanged. The app passes
`app._handle_pending_actions` (typed `confirm` / `cancel` in the console). Spoken words are
never passed to it.
