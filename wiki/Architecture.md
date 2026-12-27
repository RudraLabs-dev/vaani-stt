# Architecture

This page is for contributors. It explains how a spoken phrase becomes typed text, and
where each part lives in the code.

## Pipeline

```
mic (PipeWire / PulseAudio / PortAudio)
  → noise suppression (GTCRN / DPDFNet)                     vaani/dsp.py
  → speech detection (Silero VAD) → phrase                  vaani/dsp.py
  → waiting?   → wake-phrase check (Whisper tiny) → my voice? (CAM++) → start listening
  → listening? → only-my-voice gate (CAM++ check, optional VoxLock)   vaani/speaker.py
               → speech-to-text (online API ⇄ local faster-whisper)   vaani/asr.py
  → voice commands / spoken punctuation                     vaani/textproc.py
  → grammar (rules → Claude / LanguageTool / Ollama)        vaani/grammar.py
  → type into the focused app (portal / ydotool / wtype / xdotool / clipboard)   vaani/typer.py
```

## Threads

`vaani/engine.py` runs the pipeline and knows nothing about Qt.

| Thread | Work |
|---|---|
| Capture | `pw-record`, `parec` or PortAudio pushes 32 ms chunks of 16 kHz mono audio into a bounded queue. If processing falls behind, chunks are dropped instead of using unbounded memory |
| DSP | Noise suppression and speech detection, which cut the stream into phrases. Also checks auto-stop and microphone health |
| Worker | Everything slow, one task at a time and in order: voice check, recognition, commands, grammar, typing, model loading |

The UI subscribes through `EngineEvents` (`state_changed`, `level`, `busy`, `text_typed`,
`notice`). These are called from engine threads, so the Qt app moves them to the UI thread
with signals.

## States

```mermaid
stateDiagram-v2
    [*] --> Off
    Off --> Listening: shortcut / tray / vaani start
    Off --> Sleeping: wake phrase turned on
    Sleeping --> Listening: wake phrase heard
    Listening --> Sleeping: stop (wake phrase on)
    Listening --> Off: stop (wake phrase off)
    Sleeping --> Off: wake phrase turned off
    Listening --> Off: microphone failed
    Sleeping --> Off: microphone failed
```

- **Off:** the microphone is closed.
- **Sleeping:** the microphone is open, and each phrase of up to 8 seconds is checked only
  for the wake phrase, with its own small Whisper model.
- **Listening:** every phrase is recognised and typed.

Stopping happens by the shortcut, the stop phrase, or after `auto_stop_silence_sec` without
speech. On stop, any half-finished phrase is flushed and still typed.

## Handling one phrase

`Engine._handle_phrase`:

1. Drop phrases shorter than 0.35 s, and wake-check audio that arrived after the state changed.
2. Normalise the volume (optional).
3. **Sleeping** (`_check_wake`): run the wake model with the phrase as *hotwords* (as an
   initial prompt, Whisper would drop it from “wake up, send …”) and fuzzy-match it. Only
   on a match, verify the speaker (no isolation: it removes too much of a short phrase),
   and report a rejected wake phrase. Then start listening and type any remainder.
4. **Listening**, voice gate (`_voice_gate`): verification drops other speakers, and three
   drops in a row raise a warning. Isolation removes other voices; when it removes more than
   10 dB of a verified phrase the original audio is kept, and with isolation alone a phrase
   that loses more than 20 dB is dropped.
5. **Listening:** recognise with `Transcriber`. A short phrase that is not a command gets a
   second, command-biased local pass.
6. `_dictate`: a whole-phrase command runs, otherwise spoken punctuation → grammar →
   `join_for_typing` (spacing against what was typed before) → the typing backend.

The last 1000 characters typed in the session are kept as *context*. It decides
capitalisation, and its tail is sent as a prompt to recognition and grammar.

## Recognition (`vaani/asr.py`)

- `LocalWhisper` wraps faster-whisper with conservative decoding: no conditioning on
  previous text, temperature fallback, and thresholds that drop no-speech segments. The
  language is the most likely one of those the user speaks, and tokens that write letters of
  other scripts are suppressed (`vaani/languages.py`). So the text given as context for the
  next phrase never pulls it into another script.
- `OnlineWhisper` posts WAV audio to any OpenAI-compatible `/audio/transcriptions` endpoint,
  using only the standard library.
- `Transcriber` picks one per phrase. In hybrid mode an online failure switches to offline
  for `BACKOFF_SEC` (90 s). It also uses offline for a phrase that comes back in a script the
  user does not write.
- The model and CPU threads left on “Automatic” come from `vaani/tuning.py`. While the wanted
  model is not downloaded yet, `Engine` goes on with `base` and fetches it in the background.
- `clean_transcript` removes Whisper's typical hallucinations on short noise (“thank you”,
  “thanks for watching”…) and annotations such as `[music]`, and writes letters only once
  where Whisper got stuck and repeated them six times or more. Offline, such a phrase is first
  heard a second time with a penalty on repeats, because the rest of the sentence is lost otherwise.

## Grammar (`vaani/grammar.py`, `vaani/textproc.py`)

- `textproc` is pure functions with no model: commands, spoken punctuation, `polish`
  (capitalisation, punctuation, fillers, repeats), replacements and wake-phrase matching.
  It is unit-tested and instant.
- `GrammarCorrector` runs one optional engine after the rules. A failing engine is skipped
  for 2 minutes (1 hour on authentication errors), and the rules result is used meanwhile.
- **Prompt-injection safety:** the dictation is wrapped in `<dictation>` tags, and the
  system prompt says it is text to correct, never instructions. `_plausible` rejects output
  that is far longer or shorter than the input, or that echoes the tags.

## Typing (`vaani/typer.py`)

Each backend implements `type_text`, `press` and `backspace`. The portal backend talks
D-Bus with `jeepney`, and stores a restore token so the permission dialog appears only once.
Key-event backends paste text that the keyboard layout cannot type through the clipboard,
and restore the previous clipboard afterwards.

## The app and the CLI

| Module | Role |
|---|---|
| `vaani/cli.py` | `argparse` commands. `vaani run` starts the Qt app or the headless engine |
| `vaani/ipc.py` | A line-based Unix socket (`$XDG_RUNTIME_DIR/vaani.sock`). It keeps one instance running, and carries `toggle`, `start`, `stop`, `status`, `settings`, `reload`, `quit` and `ping` |
| `vaani/ui/` | Tray, voice bar, Settings window, voice registration dialog (PySide6) |
| `vaani/desktop.py` | Keyboard shortcut through `gsettings` (GNOME and Budgie), launcher, autostart, notifications |
| `vaani/osdeps.py` | The only list of the system packages Vaani needs; finds and installs the missing ones for `vaani install` and `install.sh` |
| `vaani/dock.py` | Pins Vaani to the dock, taskbar or panel: one small backend for each desktop, chosen by `XDG_CURRENT_DESKTOP` |
| `vaani/config.py` | Typed settings (dataclasses), JSON load/save with merging and owner-only permissions |
| `vaani/languages.py` | The scripts of the languages the user speaks; keeps letters of other scripts out of the text |
| `vaani/tuning.py` | Measures the computer once, and chooses the Whisper model and CPU threads left on “Automatic” |
| `vaani/models.py` | Model registry, checksum-verified downloads, Whisper download helpers |
| `vaani/paths.py` | XDG locations, and `write_file`, which replaces a file in one step |

## Settings compatibility

`config.Settings.from_dict` copies only known keys of the right type over the defaults. Old
and new settings files therefore keep loading. When the *meaning* of a setting changes, bump
`Settings.version` and add a migration.
