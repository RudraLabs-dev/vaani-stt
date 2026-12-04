# Wake Phrase

With the wake phrase on, you can start voice typing by saying **“wake up”** (or your own
phrase) instead of pressing the shortcut.

## Turn it on

- **Settings → Wake word →** *Start voice typing when I say the wake phrase*, or
- the tray menu: **Listen for wake phrase**.

## How it works

Vaani then has three states:

| State | Microphone | What Vaani does |
|---|---|---|
| **Off** | Closed | Nothing. Only the shortcut or the tray starts dictation |
| **Waiting** for the wake phrase | Open | Checks each short phrase (up to 8 seconds) for the wake phrase. Nothing is typed, and the audio is analysed only on your computer |
| **Listening** | Open | Everything you say is typed |

- Say the wake phrase → Vaani plays a chime and starts listening.
- You can keep talking in the same breath: “wake up, send the report today” starts listening
  and types “send the report today”. The rest is typed only when it has two or more words.
- Say the stop phrase (“stop listening”), press the shortcut, or stay silent for the
  auto-stop time → Vaani goes back to **waiting** for the wake phrase, not to off.
- If the microphone fails, Vaani goes to **off** and shows an error, so it does not keep
  reopening a broken microphone.

While waiting, the wake check uses its own small Whisper model (“tiny” by default), and
never an online service, even in hybrid or online mode.

## Options

| Setting | Default | Notes |
|---|---|---|
| Wake phrase | `wake up` | Two or three distinct words work best. Avoid words you often say while dictating |
| Stop phrase | `stop listening` | Also works as a voice command whenever you dictate |
| Match tolerance | 0.75 | From 0.5 (triggers easily, more false alarms) to 0.99 (must be exact). Recognition slips such as “wakeup”, “wake-up” or “make up” still match at the default |
| Wake model | tiny | `base` or `small` recognise the phrase better but use more CPU while waiting |

## Combined with Only My Voice

When *Ignore phrases spoken by other people* is on (see [Only My Voice](Only-My-Voice)),
only you can wake Vaani: when Vaani hears the wake phrase, it also checks that the voice is
yours. If it is not, Vaani stays asleep and shows *“Heard ‘wake up’, but it did not sound
like your registered voice”*. Voice isolation is not used for the wake check.

## Troubleshooting

- **It does not wake up, and a notification says the voice did not match:** your voice print
  does not match this microphone. Register your voice again with the microphone you use now
  (see [Only My Voice](Only-My-Voice)).
- **It does not wake up, and nothing is shown:** lower the match tolerance a little, say the
  phrase clearly and on its own, or pick the `base` wake model. Check the microphone with
  `vaani doctor --mic`. For details, start Vaani with `vaani --debug run`: the log then shows
  what the wake check heard for each phrase.
- **It wakes up by itself:** raise the match tolerance, or choose a less common phrase.
- **CPU use while idle:** waiting for the wake phrase keeps the microphone, noise
  suppression and speech detection running, and runs Whisper on every phrase it hears.
  Turn the wake phrase off when you do not need it. A lighter keyword spotter is on the
  [Roadmap](Roadmap).
