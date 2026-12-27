# Command Line

Everything the tray does is also available as a `vaani` command, so you can bind it to
keys or use it from scripts.

```text
vaani [--debug] [--version] <command> [options]
```

`--debug` writes detailed logs and also prints them to the terminal. Without a command,
`vaani` is the same as `vaani run`.

## Commands

| Command | What it does |
|---|---|
| `vaani` / `vaani run` | Starts the app (tray icon and voice bar). If it is already running, opens Settings |
| `vaani run --headless` | Starts without any window or tray, for servers and tiling window managers. Control it with the commands below; Ctrl+C quits |
| `vaani toggle` | Starts or stops voice typing. This is what the keyboard shortcut runs |
| `vaani start` / `vaani stop` | Starts / stops voice typing |
| `vaani status` | Prints the engine state as JSON |
| `vaani settings` | Opens the Settings window |
| `vaani quit` | Quits the running app |
| `vaani enroll [--seconds N]` | Registers your voice in the terminal: five sentences, N seconds each (default 5) |
| `vaani transcribe FILE… [--offline] [--model SIZE]` | Runs the whole pipeline, except typing, on WAV files and prints one JSON line per phrase |
| `vaani download [--all] [--whisper SIZE…]` | Downloads models for offline use |
| `vaani shortcut [--binding KEYS] [--remove] [--force]` | Sets up the keyboard shortcut (GNOME and Budgie; elsewhere it prints the steps) |
| `vaani dock [--remove]` | Pins Vaani to the dock, taskbar or panel, or unpins it. See [Desktop Support](Desktop-Support#dock-taskbar-or-panel) |
| `vaani install [--autostart] [--no-system-packages]` | Adds the missing [system packages](Installation#system-packages) (Ubuntu and Debian; sudo asks for your password), and the launcher, icon, dock icon and shortcut for this user. `--autostart` also starts Vaani at login; `--no-system-packages` leaves the system packages alone |
| `vaani doctor [--mic]` | Checks the microphone, typing methods, models and keys; `--mic` also records a 3-second test |

`toggle`, `start` and `settings` start Vaani first if it is not running, so the shortcut
always works. The other control commands print “Vaani is not running.” and exit with
status 1.

## Examples

```bash
# Start/stop dictation from a script or a window-manager key binding
vaani toggle

# What is Vaani doing?
vaani status
# {"state": "listening", "mode": "hybrid", "typing": "portal", "online_asr": true,
#  "voice_enrolled": false, "grammar_engine": "rules", "last_error": ""}

# Use Ctrl+Super+V instead of Ctrl+Super+H (GNOME and Budgie)
vaani shortcut --binding '<Control><Super>v'

# Get everything for fully offline use, including the "small" Whisper model
vaani download --all --whisper base small tiny

# Check again how fast this computer is, for the automatic choice of the model
vaani download --measure

# Test recognition on a recording, offline, with the "small" model
vaani transcribe meeting.wav --offline --model small

# Sway, i3 and similar: run without a tray, bind a key to `vaani toggle`
vaani run --headless
```

## `vaani status` fields

| Field | Meaning |
|---|---|
| `state` | `off`, `sleeping` (waiting for the wake phrase) or `listening` |
| `mode` | `hybrid`, `offline` or `online` |
| `typing` | The typing method in use, or `(not started)` before the first dictation |
| `online_asr` | `true` if the next phrase would go to the online provider |
| `voice_enrolled` | `true` if a voice is registered |
| `grammar_engine` | The engine that corrected the last phrase |
| `last_error` | The last error message, or empty |

## `vaani transcribe` output

One JSON object per phrase, for example:

```json
{"seconds": 2.4, "raw": "please send the report comma thanks", "text": "Please send the report, thanks.", "asr": "offline:base", "asr_seconds": 0.61, "grammar": "rules", "language": "en"}
```

`raw` is what the speech recognition heard, and `text` is what would have been typed. With
voice verification on, phrases from other speakers show `"skipped": "different voice"`.

## `vaani download`

Without options it fetches speech detection, light noise suppression and the Whisper
models your settings use. `--all` adds strong noise suppression, the speaker model and
VoxLock. `--whisper` names the Whisper sizes to fetch instead of the configured ones.
See [Models](Models).

## Exit status

`0` on success, `1` on errors. That includes “not running”, a download that failed, and
`vaani shortcut` and `vaani dock` on a desktop where you have to do it by hand (they say how).
