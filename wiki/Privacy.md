# Privacy

Vaani has no telemetry. It contacts the network only to download models, and to use the
online services you choose.

## What stays on your computer

- **Audio** is processed in memory and is never written to disk.
- **The voice print and voice sample** are stored in `~/.local/share/vaani/voice`, readable
  only by you, and are never uploaded, in any mode.
- **While waiting for the wake phrase**, the microphone is open, but audio is analysed only
  on your computer and is never sent anywhere, even in hybrid or online mode.
- **The log** (`~/.local/state/vaani/vaani.log`) records which engines ran and how long they
  took, not what you said. With `--debug`, the text heard while waiting for the wake phrase
  is also logged.

## What can leave your computer

| Service | When | What is sent |
|---|---|---|
| Online speech (Groq, OpenAI, custom) | Hybrid or online mode, with an API key | The audio of each phrase, the language if set, your *My vocabulary* words and the last ~200 characters dictated in this session |
| Claude | Grammar engine Claude, or Automatic once you set up Claude credentials; never in offline mode | The text of each phrase and up to 400 characters typed before it |
| LanguageTool public server | Only when you choose LanguageTool as the grammar engine and keep the default URL; never in offline mode | The text of each phrase |
| Ollama, self-hosted LanguageTool | When chosen, or by Automatic | Goes to the server you configured (normally your own computer) |
| GitHub, Hugging Face | Model downloads | Ordinary download requests, no personal data |

With the **default settings** (hybrid mode, Automatic grammar engine) and no API keys or
Claude credentials, **nothing you say or dictate leaves your computer**. Text and audio go
online only to services you set up yourself.

### Keep everything on your computer, even with keys set up

Choose one:

- **Offline only** mode (tray → Mode, or Settings → General). Online engines are skipped
  even when configured. Ollama and a LanguageTool server on `localhost` still work.
- Or stay in hybrid mode, but set **Settings → Grammar → Engine** to *Built-in rules only*
  or a local engine, and remove the online speech key.

## API keys

Keys pasted in Settings are stored in plain text in `~/.config/vaani/settings.json`, which
is readable only by your user. Environment variables (`GROQ_API_KEY`, `OPENAI_API_KEY`,
`ANTHROPIC_API_KEY`) and `ant auth login` keep keys out of that file. Storing keys in the
system keyring is planned (see [Roadmap](Roadmap)).

`vaani doctor` shows only whether a key exists, never the key itself.

## Keyboard control

Typing into other apps needs permission to send key presses. On GNOME and KDE, Vaani asks
through the desktop's “Remote desktop” portal, and the desktop shows a dialog the first
time. Vaani types only text that was recognised from your speech, or the result of a voice
command.

To make Vaani ask again, delete `~/.local/share/vaani/portal_restore_token`.

## Removing your data

| Data | How |
|---|---|
| Voice print | Settings → My voice → **Delete my voice data** |
| Settings and keys | Delete `~/.config/vaani` |
| Everything | `./scripts/uninstall.sh --purge` |
