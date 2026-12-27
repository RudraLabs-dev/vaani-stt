# Vaani: voice typing for Linux

Vaani types what you say into any app (editor, browser, chat, terminal), like
**Windows Voice Typing (Win + H)**, on Ubuntu and other Linux desktops.

It works **offline** (Whisper on your computer), **online** (faster and more
accurate cloud speech), or **hybrid** (online when available, offline otherwise).

📖 Full documentation: the [Vaani wiki](https://github.com/RudraLabs-dev/vaani-stt/wiki).

| | |
|---|---|
| 🎙️ **Voice typing anywhere** | Press a shortcut or click the mic and talk. Each phrase is typed when you pause. |
| 🔇 **Noise suppression** | Neural noise removal (GTCRN / DPDFNet) runs in real time before speech detection. |
| 🧑 **Only my voice** | Register your voice once. Vaani ignores other people (speaker verification) and can strip other voices out of your speech (VoxLock voice isolation). |
| 👋 **Wake phrase** | Say “wake up” (or your own phrase) to start typing hands-free; “stop listening” to stop. |
| ✍️ **Grammar auto-correct** | Built-in rules always run. Optionally add Claude (online), LanguageTool, or a local LLM via Ollama (offline). |
| 🗣️ **Voice commands** | “comma”, “full stop”, “question mark”, “new line”, “new paragraph”, “delete that”, “press enter”, “stop listening”. |
| 🇮🇳 **Hindi & Hinglish** | Hindi (Devanagari), Hinglish (Roman), English and other Whisper languages. |
| ⚙️ **Everything configurable** | A Settings window for every option, plus a tray icon and a floating voice bar. |

## Supported systems

| System | Status |
|---|---|
| Ubuntu 24.04 and newer, GNOME on Wayland (the default) | ✔ Supported, tested on 24.04 and 26.04 |
| Ubuntu 24.04 and newer, GNOME on X11 (“Ubuntu on Xorg”) | ◐ Should work (typing via the portal or `xdotool`), not tested yet |
| Ubuntu 22.04, GNOME | ◐ Should work, not tested yet. Records with PulseAudio (`parec`). The typing permission dialog may appear each time Vaani starts, because 22.04's portal cannot remember the choice |
| Kubuntu, Xubuntu, Ubuntu MATE, Linux Mint and other flavours | ◐ Works, but you add the keyboard shortcut yourself (Vaani prints the steps). On X11 install `xdotool` for typing |
| Ubuntu 20.04 and older | ✘ Not supported (Python 3.8 is too old; Vaani needs Python 3.10+) |
| Ubuntu Server, WSL, no desktop | ✘ Nothing to type into. Only `vaani transcribe file.wav` works |

Requirements: Python 3.10+, a desktop session, PipeWire or PulseAudio. Works on
x86-64; ARM64 should work but is untested.

## Install

### With pipx

```bash
sudo apt install pipx && pipx ensurepath    # once; then open a new terminal
pipx install "vaani-stt[all]"
vaani install                               # app launcher and keyboard shortcut; add --autostart to start at login
vaani download                              # offline models, chosen for this computer
```

The package on [PyPI](https://pypi.org/project/vaani-stt/) is called `vaani-stt`; the command is `vaani`.
To upgrade, run `pipx upgrade vaani-stt`. pipx does not check the system libraries as the
installer below does: if Vaani does not start, see
[Installation](https://github.com/RudraLabs-dev/vaani-stt/wiki/Installation#recommended-system-packages).

### From source

```bash
git clone https://github.com/RudraLabs-dev/vaani-stt.git && cd vaani-stt
./scripts/install.sh            # user install, no sudo; add --autostart to start at login
```

The installer:
- checks that this system can run Vaani; if something is missing, it lists it and stops
  without installing anything;
- creates a private Python environment in `~/.local/share/vaani/venv`;
- adds the `vaani` command, an app launcher (pinned to the dock, taskbar or panel), and a
  keyboard shortcut (set automatically on GNOME and Budgie; on other desktops it prints the steps, see
  [Keyboard shortcut on other desktops](#keyboard-shortcut-on-other-desktops));
- downloads the small offline models, checks how fast this computer is, and chooses the best
  speech model it can run well. Nothing needs to be set up before the first use.

Recommended extras (one-time, needs sudo, from the source folder):

```bash
./scripts/install-system-deps.sh   # XWayland libraries, wl-clipboard, libportaudio2, xdotool, pulseaudio-utils
```

Check everything with `vaani doctor`.

## Use

1. Start **Vaani** from the app grid, or run `vaani`. A microphone icon appears in the top bar.
2. Click into the text box where you want to type.
3. Press the shortcut (default **Ctrl + Super + H**) or click the tray icon, then talk.
   The icon turns red while it listens. Pause briefly after each phrase and it gets typed.
4. Press the shortcut again, or say **“stop listening”**, to stop. Vaani also stops by itself after 30 s of silence (configurable).

**The first time it types**, GNOME asks whether Vaani may control the keyboard
(“Remote desktop” permission). Allow it and tick *remember*, so it never asks again.

### Voice commands while dictating

| Say | Result |
|---|---|
| “comma”, “full stop”, “question mark”, “exclamation mark”, “colon” | , . ? ! : |
| “new line” / “new paragraph” (also “nayi line”, “नई लाइन”) | line break(s) |
| “open quote … close quote”, “open bracket … close bracket” | “…”  (…) |
| “delete that” / “scratch that” | removes the last phrase |
| “press enter”, “press tab”, “backspace” | the key |
| “stop listening” (or your stop phrase) | stops voice typing |

### Command line

```bash
vaani                # start the app
vaani toggle         # start/stop dictation (what the shortcut runs)
vaani status         # engine state as JSON
vaani settings       # open Settings
vaani enroll         # register your voice from the terminal
vaani download --all # fetch every model, for fully offline use
vaani transcribe rec.wav --offline   # test the pipeline on a recording
vaani shortcut --binding '<Control><Super>v'
vaani dock           # pin Vaani to the dock, taskbar or panel (--remove unpins it)
vaani run --headless # no UI (servers, tiling WMs): control with `vaani toggle`
vaani doctor         # diagnose microphone, typing, models, keys
```

### Keyboard shortcut on other desktops

On GNOME (Ubuntu's default desktop) and Budgie Vaani sets the shortcut itself. Other desktops need it once by
hand: add a custom shortcut that runs `vaani toggle` (use the full path that `vaani shortcut`
prints if `~/.local/bin` is not on your PATH):

| Desktop | Where |
|---|---|
| KDE Plasma 6 (Kubuntu) | System Settings → Keyboard → Shortcuts → Add New → Command or Script… |
| KDE Plasma 5 | System Settings → Shortcuts → Custom Shortcuts → Edit → New → Global Shortcut → Command/URL |
| Xfce (Xubuntu) | Settings → Keyboard → Application Shortcuts → + Add |
| MATE (Ubuntu MATE) | Control Center → Keyboard Shortcuts → Add |
| Cinnamon (Linux Mint) | System Settings → Keyboard → Shortcuts → Add custom shortcut |
| LXQt (Lubuntu) | Preferences → LXQt Settings → Shortcut Keys → Add |

## Settings overview

| Tab | What you can change |
|---|---|
| General | Mode (offline / hybrid / online), language, shortcut, voice bar, auto-stop, sounds, start at login |
| Speech | Offline Whisper model (tiny → large-v3-turbo), beam size, threads, your vocabulary (names, jargon); online provider (Groq / OpenAI / custom), API key, model |
| Audio & noise | Microphone, mic test meter, noise suppression level, speech-detection threshold, pause length, max phrase length |
| My voice | Register / delete voice, “ignore other people” and threshold with a live test, voice isolation |
| Wake word | Wake/stop phrases, tolerance, wake model |
| Grammar | On/off, engine (auto / rules / LanguageTool / Claude / Ollama), style, each built-in rule, your custom words, try-it box |
| Typing | Method (portal / ydotool / wtype / xdotool / clipboard), paste shortcut, spacing, key delay, test button |

Settings live in `~/.config/vaani/settings.json` (owner-only permissions, because it can hold API keys).

### Online services (optional)

- **Speech (hybrid/online):** Groq (`whisper-large-v3-turbo`, set `GROQ_API_KEY` or paste the key in Settings), OpenAI, or any OpenAI-compatible `/audio/transcriptions` endpoint.
- **Grammar with Claude:** run `ant auth login` (Claude Console sign-in), or set `ANTHROPIC_API_KEY`, or paste a key in Settings → Grammar. The default model is Claude Opus 5.5 at low effort, with server-side refusal fallback enabled. Pick Claude Haiku 5.5 for the lowest cost and latency.
- **LanguageTool:** choose it as the engine to use the free public server, or point it at your own server (`http://localhost:8081/v2`) to keep it offline.
- **Automatic** (the default engine) uses only what you have set up: Claude once you add credentials, a LanguageTool server on `localhost`, or a running Ollama. It never sends your text to the public LanguageTool server.
- **Ollama:** `ollama pull llama3.2`, then choose the “Local LLM via Ollama” engine (works offline).

In **offline** mode nothing leaves your computer; online engines are skipped
even if configured. If an online service fails in hybrid mode, Vaani falls back
to offline for a while without interrupting you.

## Privacy

- Audio is processed in memory and never written to disk.
- While waiting for the wake phrase, the microphone is open but audio is only analysed locally.
- Your voice print (`~/.local/share/vaani/voice`, owner-only) is never uploaded, in any mode.
- Online mode sends each phrase’s audio to your speech provider, and the recognised text to your grammar engine. Nothing else is sent.

## Troubleshooting

- **Nothing gets typed:** run `vaani doctor`. On GNOME the default method is the
  *portal*: make sure you allowed the permission prompt. To reset that choice, delete
  `~/.local/share/vaani/portal_restore_token`. On X11 desktops without the portal, install `xdotool`.
- **Microphone does nothing:** run `vaani doctor --mic` (3 s test recording). It shows the sound
  server (PipeWire or PulseAudio), the recorder Vaani uses, the level, and whether the input is muted.
  If the mic stops while you dictate, Vaani now tells you and turns dictation off.
- **Hindi / emoji / accents come out wrong:** these are pasted via the clipboard.
  Install `wl-clipboard` (`install-system-deps.sh` does). In
  terminals, set Settings → Typing → Paste shortcut to Ctrl+Shift+V.
- **The voice bar doesn’t float / takes focus:** on Wayland it needs the XWayland libraries (see `install-system-deps.sh`).
  Without it Vaani shows only the tray icon while you dictate (you can still open the bar from the tray).
- **Other people get typed:** register your voice and turn on *Ignore phrases spoken by other people*;
  raise the threshold if needed, or use *Test* to see your match score.
- **Text in the wrong language:** in Settings → General, tick only the languages you speak.
- **Too slow:** pick a smaller model (“base” or “tiny”), or use hybrid mode with Groq.
- **Typing on other desktops:** KDE/wlroots work with `wtype`; any desktop works with
  [`ydotool`](https://github.com/ReimuNotMoe/ydotool) once `ydotoold` is running.
- Logs: `~/.local/state/vaani/vaani.log` (`vaani --debug run` for more detail).

## How it works

```
mic (PipeWire) → noise suppression → speech detection (Silero VAD) → phrase
   → waiting? → wake-phrase check (Whisper tiny) → is it my voice? (CAM++) → start listening
   → listening? → only-my-voice gate (CAM++ speaker check, optional VoxLock isolation)
   → speech-to-text (online Whisper API ⇄ local faster-whisper)
   → voice commands / spoken punctuation → grammar (rules → Claude/LanguageTool/Ollama)
   → type into the focused app (portal / ydotool / wtype / xdotool / clipboard)
```

| Module | Role |
|---|---|
| `vaani/engine.py` | Threads and state machine (off / waiting for wake phrase / listening) |
| `vaani/audio.py`, `dsp.py` | Capture, denoising, phrase detection |
| `vaani/speaker.py` | Enrollment, verification, voice isolation |
| `vaani/asr.py` | Local and online recognition with hybrid fallback |
| `vaani/textproc.py`, `grammar.py` | Commands, punctuation, rule-based and model-based correction |
| `vaani/typer.py` | Typing backends (RemoteDesktop portal over D-Bus, etc.) |
| `vaani/ui/` | Tray, voice bar, Settings, voice registration (PySide6) |
| `vaani/cli.py`, `ipc.py` | CLI, single-instance socket |
| `vaani/desktop.py`, `dock.py` | Keyboard shortcut, launcher, autostart; pinning to the dock, taskbar or panel |

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[all,dev]"
.venv/bin/vaani download --all
.venv/bin/python -m pytest          # unit + end-to-end engine tests (recorded audio, no mic)
```

Every code change merged into `main` is tested by GitHub Actions and released as a new version
after approval. The wiki is written in [`wiki/`](wiki/) and published by CI: edit it there, not in
the browser. Details: [CI and Releases](https://github.com/RudraLabs-dev/vaani-stt/wiki/CI-and-Releases).

Release plans: [docs/RELEASE_PLAN.md](docs/RELEASE_PLAN.md).
