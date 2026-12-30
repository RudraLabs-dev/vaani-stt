# Development

## Set up

```bash
git clone https://github.com/RudraLabs-dev/vaani-stt.git && cd vaani-stt
python3 -m venv .venv && .venv/bin/pip install -e ".[all,dev]"
.venv/bin/vaani download --all --whisper base small tiny     # models for the end-to-end tests
sudo apt install libespeak-ng1                         # speech synthesis for the wake/command tests
```

Run the app from the checkout:

```bash
.venv/bin/vaani --debug run
```

If an installed Vaani is running, quit it first (`vaani quit`): only one instance can run,
and a second start only opens the Settings window of the first.

## Tests

```bash
.venv/bin/python -m pytest          # about 2 minutes on a 4-core laptop
```

| File | Covers | Needs |
|---|---|---|
| `tests/test_textproc.py` | Commands, spoken punctuation, polishing, replacements, wake matching | Nothing |
| `tests/test_audio.py` | Recorder stream parsing and failure reporting | Nothing |
| `tests/test_platform.py` | Sound-server detection, backend choice, session type, shortcut rules | Nothing (everything is mocked) |
| `tests/test_osdeps.py` | Which system packages are missing, and installing them | Nothing (a fake system); `.github/scripts/fresh_install.sh` does it for real in a container |
| `tests/test_typing.py` | Typing and pasting text, above all Hindi, with every backend; giving the clipboard back | Nothing (small fakes of the typing programs) |
| `tests/test_dock.py` | Pinning to the dock, taskbar or panel of each desktop | Nothing (small fakes of each panel's settings) |
| `tests/test_files.py` | Safe writing of settings and other private files, unpacking models | Nothing |
| `tests/test_languages.py` | Spoken languages, blocked scripts, old settings files | Nothing (one test needs `faster-whisper`) |
| `tests/test_tuning.py` | Automatic choice of the model and threads, downloads that fail | Nothing |
| `tests/test_scripts.py` | The installer's check, and the uninstaller, in an empty home directory | Bash |
| `tests/test_version.py` | `vaani --version`, and the numbers of releases and source installs | Git and `setuptools-scm` |
| `tests/test_ui.py` | Voice bar and Settings window, drawn into memory | The libraries Qt needs |
| `tests/test_grammar.py`, `tests/test_voice_gate.py` | Choice of the grammar engine; “only my voice” decisions | Nothing |
| `tests/test_engine.py` | End-to-end engine on recorded audio: dictation, only-my-voice, microphone failure, watchdogs | Models from `vaani download --all` and Whisper `base` |
| `tests/test_hindi_speech.py` | Hindi sentences read by people: not cut, no repeated letters, not something else | Whisper `small` |
| `tests/test_wake_and_commands.py` | Wake phrase and voice commands on synthesised speech | `libespeak-ng`, Whisper `base` and `tiny` |

Tests that need models or espeak-ng are **skipped** when those are missing, so a quick
`pytest` works anywhere. CI installs everything and runs them all (see
[CI and Releases](CI-and-Releases)).

The engine tests use a `FakeCapture` that feeds WAV audio instead of a microphone and a
`FakeTyper` that records what would be typed, so no microphone, desktop or permission
dialog is needed. Keep it that way: tests must never type into the real desktop or trigger
the portal dialog.

## Checks

The code has no findings from these tools, and CI fails if one appears. The settings of `ruff` and
`mypy` are in `pyproject.toml`:

```bash
.venv/bin/ruff check .              # likely mistakes and style
.venv/bin/mypy                      # types
shellcheck scripts/*.sh .github/scripts/*.sh debian/*.sh fedora/*.sh  # sudo apt install shellcheck
```

## Code layout

```
vaani/
  engine.py      threads and state machine
  audio.py       capture backends, WAV helpers, chimes
  dsp.py         noise suppression, phrase detection
  speaker.py     enrollment, verification, voice isolation
  asr.py         local and online recognition, hybrid fallback
  textproc.py    commands, punctuation, rule-based polishing
  grammar.py     Claude / LanguageTool / Ollama engines
  typer.py       typing backends
  config.py      settings
  models.py      model registry and downloads
  desktop.py     keyboard shortcut, launcher, autostart
  osdeps.py      the system packages Vaani needs, and installing them
  dock.py        pinning to the dock, taskbar or panel of each desktop
  cli.py ipc.py paths.py
  ui/            PySide6 tray, voice bar, Settings, enrollment
scripts/         install, uninstall, system packages
tests/
wiki/            this wiki (published by CI)
docs/            release plan
```

How it fits together: [Architecture](Architecture).

## Common changes

**Add a setting**

1. Add a field with a default to the right dataclass in `vaani/config.py`. Loading merges
   by name and type, so existing settings files keep working.
2. Add the control in `vaani/ui/settings_dialog.py`.
3. Use it in the engine. `Engine.apply_settings` decides what must be rebuilt when it changes.
4. Document it on the [Settings](Settings) page (`wiki/Settings.md`).

If you change what an existing setting *means*, bump `Settings.version` and migrate old values.

**Add a voice command**

Add the phrases to `_COMMANDS` in `vaani/textproc.py` (all lower case, without punctuation),
add a test in `tests/test_textproc.py`, and list it on [Voice Commands](Voice-Commands).

**Add a typing backend**

Subclass `Typer` in `vaani/typer.py` with `available()`, `type_text()` and `press()`, register
it in `_BACKENDS` and `config.OUTPUT_METHODS`, and decide its place in `auto_backend()`.

**Add a desktop for the dock icon**

Write a function in `vaani/dock.py` that adds or removes Vaani and leaves every other app where
it is, register it in `_BACKENDS`, add a test with a fake of the panel's settings in
`tests/test_dock.py`, and list the desktop on [Desktop Support](Desktop-Support).

**Add a model**

Add a `ModelSpec` with its URL, size and SHA-256 to `MODELS` in `vaani/models.py`.

## Guidelines

- The engine must never block on the network. Every online call has a timeout and falls
  back to an offline result.
- Do not write audio to disk, and do not log dictated text at the normal log level.
- Keep the voice print local and owner-only.
- Write files that hold settings or private data with `paths.write_file`, so that a crash never
  leaves half a file behind.
- Support Python 3.10 and newer (CI tests 3.10, 3.12 and 3.14).

## Contributing

1. Create a branch and make your change, with tests.
2. Open a pull request. CI builds the package, runs the checks above and tests it on Python 3.10, 3.12 and 3.14.
3. After it is merged into `main`, CI prepares a new version and releases it once it is approved:
   see [CI and Releases](CI-and-Releases).

The repository uses **SHA-256** object IDs. Use a recent Git (2.29 is the oldest that can
read them). Some Git GUIs and libraries cannot open SHA-256 repositories yet.
