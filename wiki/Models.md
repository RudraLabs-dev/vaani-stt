# Models

Vaani uses small ONNX models for audio processing and Whisper models for speech
recognition. All of them run on your computer and are stored in
`~/.local/share/vaani/models`.

## Audio models

| Model | Used for | Size | Downloaded |
|---|---|---|---|
| Silero VAD | Speech detection | 0.6 MB | At install (`vaani download`) |
| GTCRN | Noise suppression, light | 0.5 MB | At install |
| DPDFNet2 | Noise suppression, strong | 10 MB | When first used, or `vaani download --all` |
| CAM++ (3D-Speaker, VoxCeleb) | Speaker verification, see [Only My Voice](Only-My-Voice) | 30 MB | When first used, or `--all` |
| VoxLock (int8) | Voice isolation | 73 MB | When first used, or `--all` |

They come from the [sherpa-onnx releases](https://github.com/k2-fsa/sherpa-onnx/releases).
Each download is checked against a SHA-256 checksum pinned in `vaani/models.py`, and is
saved under a temporary name until the check passes.

## Whisper models

Speech recognition uses [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
(CTranslate2, int8). The models download from Hugging Face into
`~/.local/share/vaani/models/whisper`.

| Model | Size | Notes |
|---|---|---|
| `tiny` | ~75 MB | Fastest, least accurate. The default wake-phrase model |
| `base` | ~145 MB | Fast. Good for English. Writes Hindi mostly in Roman letters, with many mistakes |
| `small` | ~480 MB | More accurate, and writes Hindi in Devanagari. Takes 3 to 4 times as long as `base` |
| `medium` | ~1.5 GB | Accurate, slow on a CPU |
| `large-v3-turbo` | ~1.6 GB | The best quality. Needs a strong CPU or a GPU |
| `distil-small.en` | | English only, fast |

### Automatic choice

The default is *Automatic*. The installer times one sentence with `base`, using 2, 4 and 8 CPU
threads as far as the processor has them. Vaani then uses the fastest number of threads (more
are not always faster: in one virtual machine, 4 threads took over four times as long as 2).
It uses `small` if a sentence should take at most 3 seconds with it, and the computer has at
least 4 GB of memory and 1.5 GB of free disk. Otherwise it uses `base`. If `small` cannot be
downloaded, Vaani works with `base` and tries again when it starts.

`vaani doctor` shows the result. After a hardware change Vaani measures again by itself; to do
it by hand, run `vaani download --measure`.

### Your own choice

Pick the model in **Settings → Speech → Model**. **Download** fetches it right away; otherwise
it downloads after you save, and Vaani goes on with `base` until it is there.

- If *Automatic* chose `base` and you want better accuracy, try `small`.
- For Hindi and other Indian languages, bigger models are noticeably better.
- If your CPU is slow, use hybrid mode with an online provider instead of a bigger model:
  see [Online Services](Online-Services).

faster-whisper is started with `device="auto"`, so it may use an NVIDIA GPU when
CTranslate2 finds CUDA. This has not been tested yet.

## Fully offline machines

Download everything while you have internet:

```bash
vaani download --all --whisper base tiny       # add small, medium… as needed
```

To set up a computer without internet, copy `~/.local/share/vaani/models` from a computer
that has the models to the same place on the offline one. Vaani loads Whisper models from
there without contacting the network.

`vaani doctor` lists every model with ✔ or ✘.

## Removing models

Delete files or folders in `~/.local/share/vaani/models`. Vaani downloads a model again the
next time it needs it.

## Licenses

Each model has its own license (MIT, Apache-2.0 and others). They are listed, with the
checks still open before a public 1.0, in
[docs/RELEASE_PLAN.md](https://github.com/RudraLabs-dev/vaani-stt/blob/main/docs/RELEASE_PLAN.md#6-licenses-to-verify-before-publishing).
