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

- use the microphone and the room you normally dictate in. A voice print made with one
  microphone (say, a headset) often does not match the same voice through another (say, the
  laptop's built-in microphone). **When you change microphones, register again;**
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

Short phrases are harder to recognise, so phrases under one second get a slightly lower
threshold. When three phrases in a row are dropped, Vaani shows a notification, because
this usually means your own voice no longer matches. Each dropped phrase is also written to
the log with its match score.

Use **Test: say a sentence (4 s)** to see your own match score:

- **Your own phrases are ignored:** register again with the microphone you use now. If that
  does not help, lower the threshold.
- **Other people still get typed:** raise the threshold.

## 3. Voice isolation (optional)

Turn on **Settings → My voice → Remove other voices from my speech (voice isolation)**.

VoxLock uses a sample of your voice to keep only your speech in each phrase, removing
other voices and noise before recognition.

- With *Ignore phrases spoken by other people* also on, verification decides whose phrase it
  is. If isolation then removes most of a phrase that passed verification (more than 10 dB),
  it removed your own voice, which happens with short phrases and after a change of
  microphone. Vaani then uses the phrase without isolation.
- With isolation alone, a phrase from which isolation removes almost everything (more than
  20 dB) is treated as someone else's speech and dropped.

The VoxLock model is about 70 MB and uses more CPU than verification. It helps most when
people talk at the same time as you.

## With the wake phrase

With verification on, only you can wake Vaani. When Vaani hears the
[Wake Phrase](Wake-Phrase), it checks the voice. If the voice does not match, Vaani stays
asleep and shows a notification (at most every two minutes), so you know why. Voice
isolation is not used for the wake phrase, because on a phrase that short it often removes
your own voice.

## Your voice data

- The voice print and voice sample are stored only on this computer, in
  `~/.local/share/vaani/voice`, readable only by your user.
- They are never uploaded, in any mode, including online mode.
- **Settings → My voice → Delete my voice data** deletes them. `./scripts/uninstall.sh --purge`
  also deletes them.

See [Privacy](Privacy) for everything else Vaani stores.
