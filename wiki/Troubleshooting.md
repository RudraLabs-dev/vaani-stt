# Troubleshooting

**Start with `vaani doctor`.** It checks the microphone, typing methods, models and keys,
and shows where the settings and log files are. Add `--mic` for a 3-second microphone test.

The log is `~/.local/state/vaani/vaani.log`. For more detail, quit Vaani and start it with
`vaani --debug run`.

## Nothing gets typed

1. Check that Vaani is listening: the tray icon is red, and `vaani status` shows
   `"state": "listening"`.
2. Make sure a text box has focus before you speak.
3. On GNOME the default typing method is the **portal**. Did you allow the “Remote desktop”
   dialog? To get the dialog again, delete `~/.local/share/vaani/portal_restore_token` and
   restart Vaani.
4. Use **Settings → Typing → Test typing** to test typing without speech.
5. On X11 desktops without the portal, install `xdotool`. On wlroots or KDE Wayland,
   install `wtype`. Any desktop works with `ydotool` once `ydotoold` runs.
   See [Desktop Support](Desktop-Support#typing-methods).

## The microphone does nothing

- Run `vaani doctor --mic`. It shows the sound server (PipeWire or PulseAudio), the recorder
  Vaani uses, the level, and whether the input is muted.
- Pick the right input in **Settings → Audio & noise → Microphone**, or in GNOME
  **Settings → Sound → Input**.
- *“The microphone is completely silent”* means it is muted or the wrong input is selected.
- *“Microphone stopped: …”* means the recorder failed or delivered no audio for 4 seconds.
  Vaani turns voice typing off. Fix the cause, then start again.
- On Ubuntu 22.04 (PulseAudio), make sure `pulseaudio-utils` is installed (it provides `parec`).

## Hindi, emoji or accents come out wrong

These are pasted through the clipboard. They need `wl-clipboard`, which
`vaani install` adds. In terminals, set **Settings → Typing → Paste shortcut**
to Ctrl+Shift+V.

## The shortcut does nothing

- GNOME and Budgie: run `vaani shortcut`. It reports when another shortcut already uses the keys.
  Choose others with `vaani shortcut --binding '<Control><Super>v'`.
- Other desktops: the shortcut must be added by hand: see
  [Desktop Support](Desktop-Support#other-desktops). Use the full path to `vaani` if
  `~/.local/bin` is not on your `PATH`.
- Test the command itself in a terminal: `vaani toggle`.

## The voice bar does not float, or takes focus

On Wayland it needs XWayland, which needs the libraries that
`vaani install` adds. Without them, Vaani shows only the
tray icon while you dictate. You can still open the bar from the tray.

## Other people's speech gets typed

Register your voice and turn on **Ignore phrases spoken by other people**. If others still
get through, raise the match threshold. Use **Test** to see your own match score.
See [Only My Voice](Only-My-Voice).

## My own speech is ignored

- With voice verification on, register your voice again with the microphone and room you
  use now. A voice print made with a headset often does not match the built-in microphone.
  The log shows the match score of every dropped phrase. If registering again does not
  help, lower the match threshold.
- In a quiet voice, lower **Speech detection threshold** (Settings → Audio & noise).

## Phrases are cut in the middle

Raise **Pause that ends a phrase** (default 700 ms) to 1000–1200 ms.

## Typing is slow

- Run `vaani download --measure`, then restart Vaani. It checks the speed of this computer again
  and uses the best number of CPU threads, if they are left on *Automatic*.
- Pick a smaller Whisper model (“base” or “tiny”).
- Use hybrid mode with Groq: see [Online Services](Online-Services).
- Keep *Load speech models at startup* on, so the first phrase does not wait for loading.
- A grammar engine adds a little time to each phrase. Try *Built-in rules only* to compare.

## Hybrid mode never uses the online service

- `vaani doctor` must show ✔ for *Online speech*. Environment variables set in `~/.bashrc`
  are not visible when Vaani starts from the app grid: paste the key in Settings instead.
- After an online error, Vaani stays offline for 90 seconds. Check the log for the error.

## Grammar correction does nothing

- One-word phrases are never sent to a grammar engine.
- Claude needs credentials (`ant auth login`, `ANTHROPIC_API_KEY` or a key in Settings).
  After an authentication error Vaani skips Claude for an hour. After fixing the
  credentials, save Settings or restart Vaani to try again right away.
- With the **Automatic** engine, Vaani uses only engines you have set up: Claude with
  credentials, a LanguageTool server on `localhost`, or a running Ollama. With none of them,
  only the built-in rules run. To use the public LanguageTool server, choose
  **LanguageTool** as the engine.
- In offline mode, Claude and the public LanguageTool server are skipped on purpose.
- `vaani status` shows which engine corrected the last phrase.

## Wrong words or wrong language

- Vaani starts with English. In Settings → General → **Language**, choose the language you
  speak. If you speak more than one, choose *Auto-detect* and tick only those under **I speak**.
- Add names and jargon to **My vocabulary**, and fixed spellings to **My words**.
- Try a bigger model, or an online provider. For Hindi in Devanagari you need at least `small`.

## The wake phrase misbehaves

See [Wake Phrase](Wake-Phrase#troubleshooting).

## Reporting a bug

[Open an issue](https://github.com/RudraLabs-dev/vaani-stt/issues) with:

- the output of `vaani doctor` (it never prints API keys);
- your Ubuntu (or other) version and desktop, and whether it is Wayland or X11;
- what you did, what you expected and what happened;
- the relevant part of `~/.local/state/vaani/vaani.log`.

Do not paste your `settings.json`: it can contain API keys.
