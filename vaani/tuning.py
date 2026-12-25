"""Finds the settings of offline recognition that suit this computer.

How fast Whisper runs cannot be read off the processor's name or number of cores: in some
virtual machines four threads are several times slower than two. So the installer (or
the first start) measures it once with the ``base`` model, and what the user left on
"Automatic" follows the result. A choice the user makes in Settings always wins.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Optional

import numpy as np

from . import models, paths
from .config import ASRSettings

log = logging.getLogger(__name__)

FALLBACK_MODEL = "base"  # runs well almost everywhere; the measurement uses it too
BETTER_MODEL = "small"
SLOWDOWN = 3.5  # small takes this many times as long as base
MAX_PHRASE_SEC = 3.0  # with the better model, a phrase should be typed this soon after a pause
MIN_MEMORY = 4e9  # bytes in the computer, for the better model
MIN_FREE_DISK = 1.5e9  # bytes free before the better model is downloaded
_TOKENS = 30  # about one spoken sentence


@dataclass(frozen=True)
class Tuning:
    model: str
    threads: int
    seconds: float  # for one phrase with the base model
    cpu: str  # where this was measured


def _file() -> Path:
    return paths.data_dir() / "speed.json"


def _cpu_count() -> int:
    return len(os.sched_getaffinity(0))


def _cpu() -> str:
    """Tells computers apart: the home folder may move to another one."""
    name = ""
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.lower().startswith(("model name", "cpu part")):
                name = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    return f"{name} x{_cpu_count()}"


def load() -> Optional[Tuning]:
    """The result measured on this computer, if there is one."""
    try:
        tuning = Tuning(**json.loads(_file().read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return None
    return tuning if tuning.cpu == _cpu() else None


def wanted_model(asr: ASRSettings) -> str:
    """The model to use: the user's choice, or for "auto" the one that suits this computer."""
    if asr.offline_model != "auto":
        return asr.offline_model
    tuning = load()
    return tuning.model if tuning else FALLBACK_MODEL


def usable_model(asr: ASRSettings) -> str:
    """The wanted model, or while it is not downloaded yet, the fallback if that one is there."""
    wanted = wanted_model(asr)
    if wanted != FALLBACK_MODEL and not models.whisper_available(wanted) \
            and models.whisper_available(FALLBACK_MODEL):
        return FALLBACK_MODEL
    return wanted


def threads(asr: ASRSettings) -> int:
    """CPU threads for recognition (0 = let the library decide)."""
    if asr.cpu_threads:
        return asr.cpu_threads
    tuning = load()
    return tuning.threads if tuning else 0


def needed(asr: ASRSettings) -> bool:
    """True if something is left on "Automatic" and this computer was not measured yet."""
    return (asr.offline_model == "auto" or not asr.cpu_threads) and load() is None \
        and models.whisper_available(FALLBACK_MODEL)


def measure() -> Tuning:
    """Time the base model (which must be downloaded) and remember what suits this computer."""
    path = models.ensure_whisper(FALLBACK_MODEL)
    timings = {n: _time_phrase(path, n) for n in _thread_counts(_cpu_count())}
    best = min(timings, key=lambda n: timings[n])
    tuning = Tuning(_choose_model(timings[best]), best, round(timings[best], 2), _cpu())
    log.info("Speed of this computer: %s; using %s",
             ", ".join(f"{n} threads {t:.1f} s" for n, t in timings.items()), tuning)
    paths.write_file(_file(), json.dumps(asdict(tuning), indent=2))
    return tuning


def _thread_counts(cpus: int) -> list[int]:
    return sorted({min(cpus, n) for n in (2, 4, 8)})


def _choose_model(seconds: float) -> str:
    memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    fits = models.whisper_available(BETTER_MODEL) \
        or shutil.disk_usage(paths.data_dir()).free >= MIN_FREE_DISK
    fast = seconds * SLOWDOWN <= MAX_PHRASE_SEC
    return BETTER_MODEL if fast and fits and memory >= MIN_MEMORY else FALLBACK_MODEL


def _time_phrase(path: str, cpu_threads: int) -> float:
    """Seconds to recognise one phrase. The text is made to have a fixed length."""
    from faster_whisper import WhisperModel

    model: Any = WhisperModel(path, device="cpu", compute_type="int8", cpu_threads=cpu_threads)
    token = model.hf_tokenizer.token_to_id
    prompt = [token(t) for t in ("<|startoftranscript|>", "<|en|>", "<|transcribe|>", "<|notimestamps|>")]
    features = np.zeros((model.feature_extractor.mel_filters.shape[0], 3000), dtype=np.float32)
    best = float("inf")
    for _ in range(2):  # the first run also warms up
        t0 = time.monotonic()
        model.model.generate(model.encode(features), [prompt], beam_size=1, max_length=len(prompt) + _TOKENS,
                             suppress_tokens=[token("<|endoftext|>")])
        best = min(best, time.monotonic() - t0)
    return best
