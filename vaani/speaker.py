"""Voice enrollment, speaker verification and target-voice isolation.

* :class:`SpeakerVerifier` — CAM++ speaker embeddings. A phrase is accepted
  only if it sounds like the enrolled voice (cosine similarity >= threshold).
* :class:`VoiceIsolator` — VoxLock target-speaker extraction. Removes other
  people's voices (and noise) from a phrase using the enrolled voice sample.

The voice print and sample are biometric data: they are stored only on this
computer under ``~/.local/share/vaani/voice`` with owner-only permissions and are
never uploaded, even in online mode.
"""

from __future__ import annotations

import logging
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np

from . import SAMPLE_RATE, audio, models, paths

log = logging.getLogger(__name__)

ENROLL_PROMPTS = [
    "The quick brown fox jumps over the lazy dog, and then it runs back home.",
    "Please type this message for me: I will join the meeting at four o'clock.",
    "Aaj mausam bahut achha hai, chalo shaam ko park mein ghoomne chalte hain.",
    "My voice is my password, and only my voice should be typed on this computer.",
    "Ek chhota sa note likho: kal subah das baje doctor ke paas jaana hai.",
]
MIN_ENROLL_SEC = 2.0


def _voiceprint_file() -> Path:
    return paths.voice_dir() / "voiceprint.npz"


def voice_sample_file() -> Path:
    return paths.voice_dir() / "voice_sample.wav"


def is_enrolled() -> bool:
    return _voiceprint_file().exists()


def delete_enrollment() -> None:
    for f in (_voiceprint_file(), voice_sample_file()):
        f.unlink(missing_ok=True)


@dataclass
class VoicePrint:
    embeddings: np.ndarray  # (n, dim), L2-normalised
    centroid: np.ndarray  # (dim,), L2-normalised

    @classmethod
    def load(cls) -> Optional["VoicePrint"]:
        try:
            with np.load(_voiceprint_file()) as data:
                return cls(data["embeddings"], data["centroid"])
        except (OSError, KeyError, ValueError):
            return None

    def save(self) -> None:
        paths.ensure_dirs()
        path = _voiceprint_file()
        with open(path, "wb") as fh:
            np.savez(fh, embeddings=self.embeddings, centroid=self.centroid)
        os.chmod(path, 0o600)

    def consistency(self) -> float:
        """Mean pairwise similarity of the enrollment takes (low = noisy enrollment)."""
        e = self.embeddings
        if len(e) < 2:
            return 1.0
        sims = e @ e.T
        return float((sims.sum() - len(e)) / (len(e) * (len(e) - 1)))


def _unit(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 0 else v


class SpeakerVerifier:
    def __init__(self, threads: int = 2) -> None:
        import sherpa_onnx as so

        cfg = so.SpeakerEmbeddingExtractorConfig(model=str(models.ensure("speaker")), num_threads=threads)
        self._extractor = so.SpeakerEmbeddingExtractor(cfg)
        self._lock = threading.Lock()
        self.voiceprint = VoicePrint.load()

    def reload(self) -> None:
        self.voiceprint = VoicePrint.load()

    def embed(self, samples: np.ndarray) -> np.ndarray:
        with self._lock:
            stream = self._extractor.create_stream()
            stream.accept_waveform(SAMPLE_RATE, samples)
            stream.input_finished()
            return _unit(np.asarray(self._extractor.compute(stream), dtype=np.float32))

    def score(self, samples: np.ndarray) -> float:
        if self.voiceprint is None:
            return 1.0
        e = self.embed(samples)
        to_centroid = float(e @ self.voiceprint.centroid)
        best_take = float(np.max(self.voiceprint.embeddings @ e))
        return 0.7 * to_centroid + 0.3 * best_take

    def verify(self, samples: np.ndarray, threshold: float) -> tuple[bool, float]:
        """(accepted, score). Very short phrases get a slightly relaxed threshold."""
        s = self.score(samples)
        seconds = len(samples) / SAMPLE_RATE
        if seconds < 1.0:
            threshold -= 0.08
        return s >= threshold, s

    def enroll(self, takes: list[np.ndarray]) -> VoicePrint:
        takes = [t for t in takes if len(t) >= MIN_ENROLL_SEC * SAMPLE_RATE]
        if len(takes) < 2:
            raise ValueError("Need at least two recordings of 2+ seconds each")
        emb = np.stack([self.embed(audio.normalize(t)) for t in takes])
        vp = VoicePrint(emb, _unit(emb.mean(axis=0)))
        vp.save()
        # VoxLock picks the loudest 3 s within the first 30 s of the sample.
        sample = np.concatenate([audio.normalize(t) for t in takes])[: 30 * SAMPLE_RATE]
        audio.write_wav(voice_sample_file(), sample)
        os.chmod(voice_sample_file(), 0o600)
        self.voiceprint = vp
        return vp


class VoiceIsolator:
    """VoxLock target-speaker extraction (keeps only the enrolled voice)."""

    def __init__(self, threads: int = 2) -> None:
        import sherpa_onnx as so

        if not voice_sample_file().exists():
            raise RuntimeError("Enroll your voice first (Settings → My Voice)")
        models.ensure("voxlock")
        enroll_model, chunk_model = models.voxlock_files()
        cfg = so.OfflineSpeechDenoiserConfig(
            model=so.OfflineSpeechDenoiserModelConfig(
                voxlock=so.OfflineSpeechDenoiserVoxLockModelConfig(
                    enroll_model=str(enroll_model),
                    chunk_model=str(chunk_model),
                    voice_sample=str(voice_sample_file()),
                ),
                num_threads=threads,
                provider="cpu",
            )
        )
        if not cfg.validate():
            raise RuntimeError("VoxLock model files are incomplete; re-download them")
        self._impl = so.OfflineSpeechDenoiser(cfg)
        self._lock = threading.Lock()

    def isolate(self, samples: np.ndarray) -> tuple[np.ndarray, float]:
        """Return (isolated audio, attenuation in dB). High attenuation means the
        phrase was mostly someone else."""
        with self._lock:
            out = self._impl(samples, SAMPLE_RATE)
        y = np.asarray(out.samples, dtype=np.float32)
        if out.sample_rate != SAMPLE_RATE and y.size:
            n = int(round(y.size * SAMPLE_RATE / out.sample_rate))
            y = np.interp(np.linspace(0, y.size - 1, n), np.arange(y.size), y).astype(np.float32)
        return y, audio.rms_db(samples) - audio.rms_db(y)
