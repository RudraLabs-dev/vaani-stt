# Microphone and Audio

## How audio flows

```
microphone → noise suppression → speech detection → phrase → (your voice?) → recognition
```

Audio is processed in memory in 32 ms chunks and is **never written to disk**.

## Recording backends

| Backend | Tool | Used on |
|---|---|---|
| `pipewire` | `pw-record` | PipeWire systems: Ubuntu 22.10 and newer, Fedora… |
| `pulse` | `parec` (from `pulseaudio-utils`) | PulseAudio systems such as Ubuntu 22.04, and PipeWire as a fallback |
| `sounddevice` | PortAudio (`libportaudio2`) | A last resort when neither tool is available |

**Automatic** asks `pactl` which sound server runs, then uses:

- PipeWire: `pipewire` → `pulse` → `sounddevice`
- PulseAudio: `pulse` → `sounddevice`
- unknown (no `pactl`): `pipewire` → `sounddevice` → `pulse`

Change it in **Settings → Audio & noise → Audio system**. The note under it shows the sound
server and what Automatic uses.

## Choosing the microphone

**Settings → Audio & noise → Microphone** lists the input devices. Speaker “monitor”
sources are hidden. *System default* follows the input chosen in GNOME **Settings → Sound**.
Use **Test microphone** and watch the level meter while you speak.

From a terminal:

```bash
vaani doctor --mic
```

It shows the sound server, the recorder Vaani uses, the system default input, whether it
is muted and its volume, then records 3 seconds and reports the level:

| Result | Meaning |
|---|---|
| Peak below −80 dBFS | Pure silence: the input is muted or the wrong microphone is selected |
| Peak below −35 dBFS | Very quiet: speak closer or raise the input volume |
| Peak above −1 dBFS | Clipping: lower the input volume |

## Noise suppression

| Level | Model | CPU (one core) | Use it for |
|---|---|---|---|
| Off | | 0 | A quiet room and a good microphone |
| **Light** (default) | GTCRN | about 6% | Fans, typing, light background noise |
| Strong | DPDFNet2 | about 25% | Traffic, cafés, loud fans |

Noise suppression runs before speech detection, so noise does not start phrases.
The strong model (about 10 MB) downloads the first time you choose it, or with
`vaani download --all`.

## Speech detection and phrases

Silero VAD decides when you are speaking. A phrase ends after a pause.

| Setting | Default | Change it when |
|---|---|---|
| Speech detection threshold | 0.5 | Background sounds start phrases → raise it. Quiet speech is missed → lower it |
| Pause that ends a phrase | 700 ms | Phrases are cut mid-sentence → raise it. Typing feels slow → lower it |
| Longest phrase | 20 s | Longer speech is split at this length |
| Even out loud/quiet speech | on | Each phrase is scaled to a steady level before recognition |

Phrases shorter than about a third of a second are ignored.

## When the microphone fails

Vaani watches the microphone while it is open:

- **No audio arrives for 4 seconds**, or the recorder exits: Vaani plays an error sound,
  turns voice typing off and shows *“Microphone stopped: … Run `vaani doctor --mic`”*.
- **The microphone delivers pure silence for 8 seconds** (usually muted): Vaani warns once
  and keeps listening.

See also [Troubleshooting](Troubleshooting#the-microphone-does-nothing).
