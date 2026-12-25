# Getting Started

## Your first dictation

1. Start **Vaani** from the app grid, or run `vaani`. A microphone icon appears in the top bar.
2. Click into the text box where you want to type.
3. Press **Ctrl + Super + H**, or click the tray icon, and talk.
   The icon turns red while Vaani listens.
4. Pause briefly after each phrase. About 0.7 seconds of silence ends a phrase, and Vaani
   types it.
5. To stop, press the shortcut again or say **“stop listening”**. Vaani also stops by itself
   after 30 seconds of silence. You can change this in [Settings](Settings#general).

**The first time Vaani types,** GNOME asks whether Vaani may control the keyboard
(the “Remote desktop” permission). Allow it and tick *remember*, so it does not ask again.
On Ubuntu 22.04 the portal cannot remember the choice, so the dialog can come back after
each start.

The first phrase can take a few seconds while the speech model loads. With
*Load speech models at startup* turned on (the default), this happens when Vaani starts.

## The tray menu

| Item | What it does |
|---|---|
| Start voice typing | The same as the shortcut: start or stop dictation |
| Listen for wake phrase | Turns the [Wake Phrase](Wake-Phrase) on or off |
| Only my voice | Turns voice verification on or off (see [Only My Voice](Only-My-Voice)) |
| Mode | Hybrid, Offline only or Online only |
| Show voice bar | Shows the floating bar with the level meter and the last typed text |
| Settings… | Opens the [Settings](Settings) window |
| Register my voice… | Records your voice for [Only My Voice](Only-My-Voice) |
| About Vaani | The version, and where the settings and log files are |
| Quit | Closes Vaani |

If your desktop has no system tray (for example GNOME without the AppIndicator extension),
Vaani keeps the voice bar visible all the time instead, because it is then the only way to
control Vaani.

## The voice bar

The floating voice bar shows whether Vaani is listening, a level meter and the last typed
text. Click its microphone to start or stop, and drag it anywhere on the screen. It does not
take keyboard focus, so your text keeps going to the app you are typing in.
Choose when it appears in **Settings → General → Voice bar**: while voice typing is on
(the default), always, or never.

On Wayland the bar floats above other windows only through XWayland, which needs a few more
system libraries (see [Installation](Installation#recommended-system-packages)).

## Choose a mode

| Mode | Speech recognition | Use it when |
|---|---|---|
| **Hybrid** (default) | Online when an API key is set and the service answers; otherwise offline | You want the best accuracy but must keep working without internet |
| **Offline only** | Always on your computer | Nothing should leave the computer |
| **Online only** | Always the online service | Your CPU is too slow for local Whisper |

Hybrid mode with no API keys works like offline mode: nothing you dictate leaves your
computer. Online services are used only after you set them up: see
[Online Services](Online-Services) and [Privacy](Privacy).

## Tips for good results

- **Speak in phrases, then pause.** Each pause ends a phrase. Very long phrases are cut
  at 20 seconds.
- **Tick only the languages you speak** in Settings → General. *Auto-detect* chooses between
  them, and fewer languages mean fewer mistakes. If you always speak one language, choose it
  instead of *Auto-detect*. For Hinglish see the [FAQ](FAQ).
- **Teach it your words.** Add names and jargon to **Settings → Speech → My vocabulary**.
  To always write a word a certain way, add it to **Settings → Grammar → My words**.
- **Too slow?** Pick a smaller Whisper model (“base” or “tiny”), or use hybrid mode with Groq.
- **Noisy room?** Set **Noise suppression** to *Strong*, and turn on [Only My Voice](Only-My-Voice).
- **Wrong text in a terminal?** Set **Settings → Typing → Paste shortcut** to Ctrl+Shift+V.

Next: [Voice Commands](Voice-Commands).
