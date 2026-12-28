# Roadmap

Vaani is at **0.x**: a working app, installed from source or from a GitHub release. Voice
typing is tested on Ubuntu 24.04 and 26.04 with GNOME on Wayland. On KDE Plasma, Xfce, MATE,
Cinnamon, LXQt and Budgie, pinning to the panel is tested, but voice typing is not yet
([Desktop Support](Desktop-Support)). The full plan, with reasons and open decisions, is in
[docs/RELEASE_PLAN.md](https://github.com/RudraLabs-dev/vaani-stt/blob/main/docs/RELEASE_PLAN.md).

## Milestones

| Milestone | Contents |
|---|---|
| **0.2 – Public preview** | CI, PyPI + pipx, first-run wizard, shortcuts through the GlobalShortcuts portal |
| **0.3 – Flatpak** | Flathub listing, API keys in the system keyring, AppStream screenshots |
| **0.4 – Native typing** | IBus input-method engine with live preview text, push-to-talk |
| **0.5 – Faster and lighter** | Streaming recognition, a dedicated keyword spotter for the wake phrase, automatic model choice, GPU support |
| **1.0** | Test matrix green, privacy policy, Hindi UI, license audit |

Done so far towards 0.2: the name and license (Apache-2.0) are decided, and CI tests every
change and releases it automatically ([CI and Releases](CI-and-Releases)).

## Product work, by impact

1. **IBus input-method engine**: the native way to insert text on Linux. It works in every
   toolkit, types Hindi without the clipboard, and can show live text while you speak.
2. **Streaming recognition**: words appear as you speak, and are finalised at each pause.
3. **GlobalShortcuts portal and push-to-talk** (hold a key to speak).
4. **First-run wizard**: microphone check, typing permission, shortcut, voice registration,
   offline or hybrid, model download with progress.
5. **Lighter wake word**: a keyword spotter instead of Whisper tiny, to cut idle CPU.
6. **Hindi and Indic quality**: IndicWhisper and IndicConformer models, Hinglish ↔ Devanagari
   transliteration, Hindi grammar prompts.
7. **Automatic model choice** from a CPU benchmark, and CUDA/ROCm when present.
8. **API keys in the system keyring** instead of `settings.json`.
9. **Per-app profiles**: paste shortcut and punctuation style per app.
10. **UI translation** (Hindi first) and an accessibility review.

## Packaging

1. **PyPI + pipx** for early adopters: done, see [Installation](Installation#install-with-pipx).
2. **Flatpak on Flathub** as the main channel: the microphone, typing, shortcuts and
   clipboard already go through portals.
3. **`.deb`** for apt users: done for Ubuntu 22.04, 24.04 and 26.04, see
   [Installation](Installation#install-with-apt-ubuntu).

Ideas and requests are welcome in the
[issue tracker](https://github.com/RudraLabs-dev/vaani-stt/issues).
