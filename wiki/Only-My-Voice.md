# Only My Voice

In an office, a family room or on a call, other people's speech can end up in your text.
Register your voice once, and Vaani can:

- **ignore phrases spoken by other people** (speaker verification, CAM++ model), and
- **remove other voices from your own phrases** (voice isolation, VoxLock model), for when
  someone talks over you.

Both work offline, in every mode.

## 1. Register your voice

Use one of these:

- **Settings → My voice → Register my voice…**
- the tray menu: **Register my voice…**
- the terminal: `vaani enroll` (add `--seconds 7` for longer recordings; the default is 5)

You read five short sentences aloud, in English and Hinglish, one after the other. For a
good voice print:

- use the microphone and the room you normally dictate in;
- speak in your normal dictation voice, not louder or slower;
- keep background noise and other people quiet while recording.

At the end Vaani reports a *consistency* score. Below 0.5 the recordings differ a lot
(usually because of noise), and you should register again somewhere quieter.

The speaker model (about 30 MB) downloads the first time it is needed. To fetch it ahead of
time, run `vaani download --all`.

## 2. Ignore other people

Turn on **Settings → My voice → Ignore phrases spoken by other people**, or tick
**Only my voice** in the tray menu.

Each phrase is compared with your voice print. Phrases whose match score is below the
**match threshold** (0.40 by default) are dropped and not typed.

Use **Test: say a sentence (4 s)** to see your own match score:

- **Your own phrases are ignored:** lower the threshold, or register again with the
  microphone you use now.
- **Other people still get typed:** raise the threshold.

## 3. Voice isolation (optional)

Turn on **Settings → My voice → Remove other voices from my speech (voice isolation)**.

VoxLock uses a sample of your voice to keep only your speech in each phrase, removing
other voices and noise before recognition. If isolation removes almost everything (more than
20 dB), the phrase is treated as someone else's speech and dropped.

The VoxLock model is about 70 MB and uses more CPU than verification. It helps most when
people talk at the same time as you.

## With the wake phrase

The voice check runs before the [Wake Phrase](Wake-Phrase) check, so with verification on,
only you can wake Vaani.

## Your voice data

- The voice print and voice sample are stored only on this computer, in
  `~/.local/share/vaani/voice`, readable only by your user.
- They are never uploaded, in any mode, including online mode.
- **Settings → My voice → Delete my voice data** deletes them. `./scripts/uninstall.sh --purge`
  also deletes them.

See [Privacy](Privacy) for everything else Vaani stores.
