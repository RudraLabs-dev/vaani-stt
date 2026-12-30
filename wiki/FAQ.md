# FAQ

**Is Vaani free?**
Yes. It is open source under the Apache License 2.0. Online services you choose (Groq,
OpenAI, Claude) bill you directly. Offline mode costs nothing.

**Does it need internet?**
Only once, to download the models. After that, offline mode works without a network.
See [Models](Models#fully-offline-machines).

**Is my microphone always on?**
Only while you dictate, or while it waits for the [Wake Phrase](Wake-Phrase) if you turned
that on. With the wake phrase off, the microphone is closed until you press the shortcut.

**Does Vaani record or keep my audio?**
No. Audio stays in memory and is never written to disk. In hybrid or online mode, the audio
of each phrase is sent to your speech provider. See [Privacy](Privacy).

**Which languages work?**
English, Hindi, Bengali, Marathi, Tamil, Telugu, Gujarati, Punjabi, Urdu, Spanish, French and
German are in the language list. Vaani starts with English. For another language, choose it
under **Settings → General → Language**. If you speak more than one, choose *Auto-detect* there
and tick each of them under **I speak**. Letters that none of them uses are never typed. For
Indian languages a bigger model (`small` or larger) or an online provider gives much better
results.

**How do I type Hinglish?**
It depends on the model. `base` mostly writes Hindi speech in Roman letters, or as an English
sentence. `small` and bigger models write it in Devanagari. If you set the language to
**English**, Hindi speech mostly comes out as English sentences: Whisper translates it. With
`base` that translation is rough, so check it.

**Can I use it in a terminal?**
Yes. Set **Settings → Typing → Paste shortcut** to Ctrl+Shift+V, so that Hindi and other
pasted text works there too.

**Does it work on KDE, Xfce, X11, Sway…?**
Mostly, but those are not tested yet. You add the keyboard shortcut by hand, and the typing
method depends on the desktop. See [Desktop Support](Desktop-Support).

**Why does GNOME ask for “Remote desktop” permission?**
On Wayland, apps cannot send key presses to other apps directly. The RemoteDesktop portal is
the safe, permission-based way to do it, without root. Tick *remember* and GNOME will not ask
again.

**Does it use my GPU?**
faster-whisper starts with automatic device selection and may use an NVIDIA GPU, but this is
not tested yet. Vaani is tuned for CPUs: the default `base` model runs well on a 4-core laptop.

**How much CPU does it use?**
Nothing while off. While dictating: noise suppression (about 6% of one core with the light
model) and speech detection all the time, plus Whisper for each phrase. The wake phrase
keeps the first two running while it waits.

**Is there push-to-talk?**
Not yet. It is planned, together with shortcuts through the GlobalShortcuts portal.
See [Roadmap](Roadmap).

**Can I see the text while I speak, before the pause?**
Not yet. Streaming recognition with live text is planned.

**Is it on PyPI, Flathub, apt or dnf?**
It is on [PyPI](https://pypi.org/project/vaani-stt/), for Ubuntu 22.04, 24.04 and 26.04 in the PPA
`ppa:rudralabs/stable`, and for Fedora 44 and 45 in the COPR project `rudralabs/stable`, always as
`vaani-stt`: see [Installation](Installation). A Flatpak is planned: see [Roadmap](Roadmap).

**Why is the package called `vaani-stt` and not `vaani`?**
The name `vaani` is taken on PyPI by an unrelated project. The command, the app and the
Python package are still called `vaani`.

**How do I report a problem?**
See [Troubleshooting](Troubleshooting#reporting-a-bug).
