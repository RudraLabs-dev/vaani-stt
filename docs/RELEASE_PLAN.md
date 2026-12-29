# Vaani: release plan

Status today (v0.1.5): a working app, installed from PyPI with pipx or from source with
`scripts/install.sh`. Voice typing has been tested on Ubuntu 26.04 (GNOME Wayland, Python 3.14,
PipeWire 1.6, 4-core CPU, no GPU) and Ubuntu 24.04 (GNOME Wayland, Python 3.12,
PipeWire 1.0, 12 cores).

**Minimum supported system: Ubuntu 22.04 or newer** (Python 3.10+), with GNOME as the
best-supported desktop. 20.04 and older are out of scope: Python 3.8, and the release is past
standard support.

On the other desktops, only these parts have been tested, with each desktop's real panel in a
test container, not in a full login session:

- **Pinning to the panel:** KDE Plasma, Xfce, MATE, Cinnamon and LXQt as shipped in Ubuntu
  22.04, 24.04 and 26.04, and Budgie in 22.04 and 26.04 (not 24.04).
- **Automatic keyboard shortcut:** Budgie 10.10 (Ubuntu 26.04).

Code paths exist, but have not been tested yet, for voice typing on those desktops (with a
manual shortcut, except on Budgie), 22.04's PulseAudio (`parec`), portal v1 (no remembered
permission) and X11 sessions (portal or xdotool).

This document covers how to get from here to a public 1.0 that people install with one click.

## 1. Decisions to make first

| Decision | Options | Recommendation |
|---|---|---|
| Name | **Decided:** app name “Vaani”, command and import package `vaani`, repository [RudraLabs-dev/vaani-stt](https://github.com/RudraLabs-dev/vaani-stt), PyPI/pip name `vaani-stt` (`vaani` is taken on PyPI by an unrelated macOS app). | Still to do: a trademark search on the IP India e-Register (classes 9 and 42), because several other speech products are called “Vaani”: PyPI `vaani`, `vaani-voice` and `vaani-speech-to-text`, a macOS dictation app, and IISc’s Project Vaani speech dataset. `vaani-stt` is ours on PyPI since v0.1.5. |
| App ID | **Decided:** `io.github.RudraLabs_dev.vaani_stt` (Flathub maps `_` back to `-` in the GitHub URL). | Set in `vaani/__init__.py`. When packaging, use it for the Flatpak ID, the `.desktop` file and the metainfo `<id>`. |
| License | **Decided:** Apache-2.0 (`LICENSE` at the repository root). | Before publishing, confirm the third-party licenses in section 6 are compatible. |
| Default online provider | Groq / OpenAI for speech; Claude for grammar | Ship with online **off until the user adds a key**. Hybrid with no keys already behaves as offline. |
| Supported desktops for 1.0 | GNOME Wayland/X11, KDE Plasma, others “best effort” | GNOME + KDE, which covers Ubuntu, Fedora, Kubuntu and Debian defaults. |

## 2. Packaging and distribution (in order)

### Phase 1: PyPI + pipx (quick, for early adopters)
- `pipx install "vaani-stt[all]"`, then `vaani install` (launcher, icon, shortcut) and `vaani download`.
- **Done:** CI builds the sdist and wheel for every release and publishes them with PyPI
  Trusted Publishing, since v0.1.5 (wiki page “CI and Releases”).
- Models still download on first use; SHA-256 checksums are already pinned in `vaani/models.py`.

### Phase 2: Flatpak on Flathub (main channel for end users)
Flatpak fits this app well because everything it needs already goes through portals:
- **Microphone:** PipeWire (`--socket=pulseaudio` or the PipeWire socket).
- **Typing:** the RemoteDesktop portal (already the default backend on Wayland).
- **Global shortcut:** add the **GlobalShortcuts portal** (GNOME 48+ and KDE), so no `gsettings` from inside the sandbox.
- **Clipboard:** Wayland clipboard inside the sandbox, or the portal's clipboard support for RemoteDesktop sessions.
- Bundle the Python dependencies with `flatpak-pip-generator`. Download models into `~/.var/app/<id>/data` at runtime with progress.
- Work items: manifest, AppStream metainfo with screenshots, OARS rating, 64/128/256 px icons, and submission to Flathub review.

### Phase 3: `.deb` for Ubuntu/Debian users who prefer apt
- Done for Ubuntu 22.04, 24.04 and 26.04: `ppa:rudralabs/stable`. The package uses the Python packages
  of Ubuntu, and brings only those that Ubuntu lacks, in `/usr/lib/vaani` (`debian/README.source`):
  four on 26.04, and also PySide6, huggingface-hub and sounddevice on the older two.
- Done for Fedora 44 and 45: the COPR project `rudralabs/stable`, made the same way (`fedora/README.md`).

### Optional later
- Snap (strict confinement needs the audio-record and remote-desktop interfaces; review effort is higher).
- AppImage (easy to make, but no automatic updates or portal metadata).
- An “offline bundle” edition with the base model and small ONNX models included (about 200 MB), for air-gapped machines.

## 3. Product work before 1.0

Ordered by impact.

1. **IBus input-method engine.** This is the native way to insert text on Linux.
   It works in every toolkit, on Wayland and X11, and handles Hindi and other
   Unicode text directly without the clipboard. It can also show *live partial
   text* (preedit) while you speak. Keep portal/ydotool as fallbacks.
2. **Streaming recognition.** Show words as you speak (sherpa-onnx streaming
   zipformer, or chunked Whisper with local agreement), and commit the final text
   at each pause.
3. **Hotkeys through the GlobalShortcuts portal**, with the gsettings method as fallback.
   Add push-to-talk (hold to speak).
4. **First-run wizard:** microphone check, typing permission, shortcut, optional voice
   registration, offline vs. hybrid choice, model download with progress bar.
5. **Lighter wake word:** a dedicated keyword spotter (sherpa-onnx KWS or openWakeWord)
   instead of Whisper tiny, to cut idle CPU while waiting for the wake phrase.
6. **Hindi/Indic quality:** evaluate AI4Bharat IndicWhisper and IndicConformer models.
   Add a Hinglish ↔ Devanagari transliteration option, and Hindi grammar prompts.
7. **Choose a model automatically from a CPU benchmark on first run.** Use CUDA/ROCm when present.
8. **Keep API keys in the system keyring** (libsecret, via the Secret portal under Flatpak)
   instead of `settings.json`.
9. **Per-app profiles:** paste shortcut for terminals, punctuation style per app.
10. **UI translation** (Hindi UI first) and screen-reader accessibility review.

## 4. Quality gates

- **CI (GitHub Actions):** done: `pytest` on Python 3.10, 3.12 and 3.14 (unit tests plus
  end-to-end engine tests, with the models cached), then the wheel and sdist build
  (`.github/workflows/tests.yml`). Still to add: ruff and mypy (both are set up in
  `pyproject.toml` and report nothing on the current code), the Flatpak build, and a UI
  smoke test under `QT_QPA_PLATFORM=offscreen`.
- **Test matrix:** Ubuntu 22.04 / 24.04 / 26.04, Fedora (GNOME), Kubuntu (KDE), an X11 session,
  a low-end 2-core laptop, and a machine with an NVIDIA GPU.
- **Accuracy and latency benchmarks:** a small consented corpus (English, Hindi,
  Hinglish, noisy rooms, two speakers talking over each other). Track word error rate and
  “pause → text” latency per release, and block regressions.
- **Manual checklist per release:** first install, permission dialog, typing in GTK, Qt,
  Electron, browser and terminal apps, Hindi paste, wake phrase, voice verification,
  online → offline fallback (unplug the network), upgrade from the previous version.

## 5. Security and privacy

- **Keyboard injection** is a powerful permission. Vaani asks once through the
  portal; document how to revoke it. Never type text that wasn't spoken.
- **Prompt injection into the grammar LLM:** dictated text is wrapped as data, and
  outputs that look like an answer instead of a correction are rejected
  (`grammar._plausible`). Keep this covered by tests.
- **Biometric data:** the voice print stays local (owner-only files) and is never uploaded.
  Offer “delete my voice data” (done) and mention it in the privacy policy.
- **Online mode:** publish a privacy policy that lists exactly what goes to which provider.
  No telemetry by default. Crash reports, if added, must be opt-in and never include audio or text.
- **Supply chain:** model checksums are pinned (done). Pin Python dependencies in release builds,
  sign release artifacts, and enable Dependabot.

## 6. Licenses to verify before publishing

| Component | License (verify) | Notes |
|---|---|---|
| faster-whisper, CTranslate2 | MIT | |
| OpenAI Whisper weights | MIT | |
| sherpa-onnx | Apache-2.0 | |
| Silero VAD | MIT | |
| PySide6 / Qt | LGPL-3.0 | Fine with dynamic linking; keep Qt replaceable (Flatpak/pip do). |
| CAM++ (3D-Speaker) speaker model | Apache-2.0 | Trained on VoxCeleb: check the dataset terms for commercial use. |
| GTCRN denoiser | check upstream repo | |
| DPDFNet denoiser | check upstream repo | |
| VoxLock (arbazsiddiqui/voxlock) | check upstream repo | Decides whether voice isolation can ship in commercial builds. |
| jeepney, numpy, anthropic SDK | MIT / BSD / MIT | |
| LanguageTool public API | Free tier with rate limits | Heavy users should self-host. |

Add a `THIRD_PARTY_NOTICES` file generated from the final dependency set.

## 7. Versioning and release process

1. SemVer: `0.x` until the 1.0 checklist is done. Keep a `CHANGELOG.md` (Keep a Changelog format).
2. Settings keep working across upgrades (unknown keys are ignored and missing keys get defaults).
   Bump `Settings.version` and add a migration whenever a setting's meaning changes.
3. **Done:** every code change merged into `main` is released after approval. CI builds and
   tests it, picks the next version from the `vX.Y.Z` tags (the next patch; raise
   `minimum_version` in `pyproject.toml` to start a new minor or major series),
   waits for approval, tags the commit, creates a GitHub Release with generated notes, and
   publishes to PyPI. Still to do: open the Flathub PR from CI.
4. Run a beta channel (Flathub beta, PyPI pre-releases) for two weeks before each minor release.

## 8. Milestones

| Milestone | Contents |
|---|---|
| **0.2 – Public preview** | Name/license decided, CI, PyPI + pipx, first-run wizard, GlobalShortcuts portal |
| **0.3 – Flatpak** | Flathub listing, keyring storage for keys, AppStream screenshots |
| **0.4 – Native typing** | IBus engine with live preview text, push-to-talk |
| **0.5 – Faster & lighter** | Streaming recognition, KWS wake word, automatic model choice, GPU support |
| **1.0** | Test matrix green, privacy policy, Hindi UI, license audit done, `.deb`/PPA |
