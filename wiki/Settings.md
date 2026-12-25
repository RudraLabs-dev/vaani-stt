# Settings

Open the Settings window from the tray menu (**Settings…**) or with `vaani settings`.
Every option is also stored in a settings file, shown in the **Key** column below.

## The settings file

- Location: `~/.config/vaani/settings.json` (or `$XDG_CONFIG_HOME/vaani/settings.json`).
- Readable only by your user, because it can hold API keys.
- Keys that are missing get their default, and unknown keys are ignored. So a file from an
  older or newer version keeps working, and a small file with only the keys you want to
  change is enough:

```json
{
  "general": { "mode": "offline", "language": "hi" },
  "asr": { "offline_model": "small" }
}
```

If you edit the file by hand, restart Vaani afterwards (`vaani quit`, then `vaani`).
To go back to all defaults, quit Vaani and delete the file.

## General

| Setting | Key | Default | Notes |
|---|---|---|---|
| Mode | `general.mode` | `hybrid` | `hybrid`, `offline` or `online`. See [Getting Started](Getting-Started#choose-a-mode) |
| Language | `general.language` | `auto` | `auto`, `en`, `hi`, `bn`, `mr`, `ta`, `te`, `gu`, `pa`, `ur`, `es`, `fr`, `de` |
| I speak | `general.languages` | `["en", "hi"]` and the desktop's language | *Auto-detect* chooses only between these, and letters of other languages are never typed |
| Keyboard shortcut | `general.hotkey` | `<Control><Super>h` | **Apply shortcut** sets it on GNOME and Budgie. Other desktops: [Desktop Support](Desktop-Support#keyboard-shortcut) |
| Voice bar | `general.overlay` | `active` | `active` (while voice typing is on), `always` or `never` |
| Stop after silence | `general.auto_stop_silence_sec` | `30` | Seconds without speech before dictation stops. `0` = never |
| Play a chime when listening starts and stops | `general.sounds` | on | |
| Show desktop notifications | `general.notifications` | on | |
| Load speech models at startup | `general.preload_models` | on | Makes the first phrase faster, costs memory from the start |
| Start Vaani when I log in | `general.start_on_login` | off | |

## Speech

**Offline recognition (Whisper on this computer)**

| Setting | Key | Default | Notes |
|---|---|---|---|
| Model | `asr.offline_model` | `auto` | `auto` ([the best one this computer is fast enough for](Models#automatic-choice)), `tiny`, `base`, `small`, `medium`, `large-v3-turbo`, `distil-small.en`. **Download** fetches it now. See [Models](Models#whisper-models) |
| Beam size | `asr.beam_size` | `1` | 1–5. Higher is a little more accurate and slower |
| CPU threads | `asr.cpu_threads` | `0` | `0` = automatic: [the fastest number, measured once](Models#automatic-choice) |
| My vocabulary | `asr.vocabulary` | empty | Names and terms to bias recognition towards, for example `Vaani, Rudra Labs, Kubernetes` |
| (file only) | `asr.compute_type` | `int8` | CTranslate2 compute type |

**Online recognition (used in Online and Hybrid modes)**

| Setting | Key | Default | Notes |
|---|---|---|---|
| Provider | `asr.online_provider` | `groq` | `groq`, `openai` or `custom` |
| API key | `asr.online_api_key` | empty | Empty = the `GROQ_API_KEY` or `OPENAI_API_KEY` environment variable |
| Base URL | `asr.online_base_url` | provider default | Needed for `custom` |
| Model | `asr.online_model` | provider default | |
| Timeout | `asr.online_timeout_sec` | `10` | Seconds. In hybrid mode, a timeout falls back to offline |

Details: [Online Services](Online-Services).

## Audio & noise

| Setting | Key | Default | Notes |
|---|---|---|---|
| Audio system | `audio.backend` | `auto` | `auto`, `pipewire`, `pulse` or `sounddevice` (PortAudio) |
| Microphone | `audio.device` | empty | Empty = the system default input. **Refresh** lists devices again |
| Level / Test microphone | | | A live meter for checking the input |
| Noise suppression | `audio.noise_suppression` | `light` | `off`, `light` (GTCRN, very low CPU) or `strong` (DPDFNet, more CPU) |
| Speech detection threshold | `audio.vad_threshold` | `0.5` | 0.1–0.95. Raise it if background sounds start phrases; lower it if quiet speech is missed |
| Pause that ends a phrase | `audio.end_silence_ms` | `700` | 200–3000 ms |
| Longest phrase | `audio.max_phrase_sec` | `20` | 5–60 s. Longer speech is split |
| Even out loud/quiet speech | `audio.normalize_volume` | on | |

Details: [Microphone and Audio](Microphone-and-Audio).

## My voice

| Setting | Key | Default | Notes |
|---|---|---|---|
| Register my voice… / Delete my voice data | | | See [Only My Voice](Only-My-Voice) |
| Ignore phrases spoken by other people | `speaker.verify` | off | Needs a registered voice |
| Match threshold | `speaker.threshold` | `0.40` | 0.1–0.9. Higher is stricter |
| Remove other voices from my speech (voice isolation) | `speaker.isolate` | off | VoxLock, about 70 MB |
| Test: say a sentence (4 s) | | | Shows your match score |

## Wake word

| Setting | Key | Default | Notes |
|---|---|---|---|
| Start voice typing when I say the wake phrase | `wake.enabled` | off | |
| Wake phrase | `wake.phrase` | `wake up` | |
| Stop phrase | `wake.stop_phrase` | `stop listening` | Works as a voice command even when the wake phrase is off |
| Match tolerance | `wake.sensitivity` | `0.75` | 0.5–0.99. Lower triggers more easily |
| Wake model | `wake.model` | `tiny` | `tiny`, `base` or `small` |

Details: [Wake Phrase](Wake-Phrase).

## Grammar

| Setting | Key | Default | Notes |
|---|---|---|---|
| Auto-correct grammar | `grammar.enabled` | on | Turns the grammar engines on or off. The built-in rules below have their own switches |
| Engine | `grammar.engine` | `auto` | `auto`, `rules`, `languagetool`, `claude` or `ollama`. Automatic uses only engines you have set up: Claude with credentials, LanguageTool on `localhost`, Ollama. See [Online Services](Online-Services#grammar-engines) |
| Style | `grammar.style` | `minimal` | `minimal` (fix mistakes only), `formal` or `casual`. Used by Claude and Ollama |

**Built-in rules (always on, offline)**: see [Voice Commands](Voice-Commands#automatic-clean-up-built-in-rules).

| Setting | Key | Default |
|---|---|---|
| Capitalise sentences and “I” | `grammar.auto_capitalize` | on |
| Add a full stop / question mark at the end of sentences | `grammar.end_punctuation` | on |
| Remove fillers (um, uh, hmm) | `grammar.remove_fillers` | on |
| Spoken punctuation | `grammar.spoken_punctuation` | on |
| Voice commands | `grammar.voice_commands` | on |

**Engines**

| Setting | Key | Default | Notes |
|---|---|---|---|
| Claude model | `grammar.claude_model` | `claude-opus-5-5` | Also `claude-sonnet-5-5`, `claude-haiku-5-5` (fastest, cheapest), or type another model ID |
| Claude API key | `grammar.claude_api_key` | empty | Empty = `ANTHROPIC_API_KEY` or `ant auth login` |
| LanguageTool server | `grammar.languagetool_url` | `https://api.languagetool.org/v2` | The free public server, used only when you choose the LanguageTool engine. A `localhost` server is also used by Automatic |
| Let LanguageTool change spelling too | `grammar.languagetool_spelling` | off | |
| Ollama server | `grammar.ollama_url` | `http://localhost:11434` | |
| Ollama model | `grammar.ollama_model` | `llama3.2` | |

**My words** (`grammar.replacements`, a map of spoken → written text): see
[Voice Commands](Voice-Commands#my-words). **Try it** runs the current grammar settings
on text you type in.

## Typing

| Setting | Key | Default | Notes |
|---|---|---|---|
| Typing method | `output.method` | `auto` | `auto`, `portal`, `ydotool`, `wtype`, `xdotool` or `clipboard`. The note under it shows what Automatic picks on your system |
| Paste shortcut | `output.paste_shortcut` | `ctrl+v` | `ctrl+v`, `ctrl+shift+v` (terminals) or `shift+insert`. Used when text is pasted through the clipboard |
| Add a space after each phrase | `output.trailing_space` | on | |
| Delay between keys | `output.key_delay_ms` | `4` | 0–50 ms. Raise it if an app drops characters |
| Test typing | | | Types a test sentence into whatever has focus after 3 seconds |

Details: [Desktop Support](Desktop-Support#typing-methods).
