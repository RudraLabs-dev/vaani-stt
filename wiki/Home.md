# Vaani: voice typing for Linux

Vaani types what you say into the app you are using: an editor, a browser, a chat
window or a terminal. It runs on Ubuntu and other Linux desktops.

- **Offline:** Whisper speech recognition runs on your computer, and nothing leaves it.
- **Online:** a cloud speech service (Groq, OpenAI or your own server), faster and more accurate on a slow CPU.
- **Hybrid** (the default): online when an API key is set and the service answers, offline otherwise.

## Start here

| I want to… | Read |
|---|---|
| Install Vaani | [Installation](Installation) |
| Dictate my first sentence | [Getting Started](Getting-Started) |
| Know what I can say | [Voice Commands](Voice-Commands) |
| Start typing hands-free | [Wake Phrase](Wake-Phrase) |
| Stop other people's voices from being typed | [Only My Voice](Only-My-Voice) |
| Change an option | [Settings](Settings) |
| Use Groq, OpenAI, Claude, LanguageTool or Ollama | [Online Services](Online-Services) |
| Use Vaani from a terminal or script | [Command Line](Command-Line) |
| Fix a problem | [Troubleshooting](Troubleshooting) and [FAQ](FAQ) |
| Work on the code | [Development](Development) and [Architecture](Architecture) |

## Features

| | |
|---|---|
| 🎙️ **Voice typing anywhere** | Press a shortcut or click the tray microphone and talk. Each phrase is typed when you pause. |
| 🔇 **Noise suppression** | Neural noise removal (GTCRN or DPDFNet) runs in real time before speech detection. |
| 🧑 **Only my voice** | Register your voice once. Vaani ignores other people, and can strip other voices out of your speech. |
| 👋 **Wake phrase** | Say “wake up” (or your own phrase) to start typing hands-free, and “stop listening” to stop. |
| ✍️ **Grammar auto-correct** | Built-in rules always run. Optionally add Claude, LanguageTool or a local LLM through Ollama. |
| 🗣️ **Voice commands** | “comma”, “full stop”, “new line”, “delete that”, “press enter”, “stop listening” and more. |
| 🇮🇳 **Hindi and Hinglish** | Hindi (Devanagari), Hinglish (Roman script), English and the other languages Whisper knows. |
| ⚙️ **Everything configurable** | A Settings window for every option, a tray icon and a floating voice bar. |

## Quick start

```bash
sudo apt install pipx && pipx ensurepath    # once; then open a new terminal
pipx install "vaani-stt[all]"
vaani install      # asks for your password if system packages are missing
vaani download
vaani
```

To install from source, or if something is missing, see [Installation](Installation).

Click into a text box, press **Ctrl + Super + H** and talk. Pause briefly after each
phrase and it gets typed. Press the shortcut again, or say **“stop listening”**, to stop.

## Project status

Vaani is a **0.x preview**. It is tested on Ubuntu 24.04 and 26.04 with GNOME on Wayland.
Other desktops and older Ubuntu releases have code paths that are not tested yet: see
[Desktop Support](Desktop-Support). Planned work is on the [Roadmap](Roadmap).

Vaani is open source under the [Apache License 2.0](https://github.com/RudraLabs-dev/vaani-stt/blob/main/LICENSE).
