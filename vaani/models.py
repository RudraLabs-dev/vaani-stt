"""Model registry and downloader.

Small ONNX models (VAD, denoisers, speaker embedding, VoxLock) come from the
sherpa-onnx GitHub releases. Whisper models are fetched by faster-whisper from
Hugging Face into ``models_dir()/whisper``. Downloads are verified by SHA-256
when a checksum is pinned, written to ``*.part`` first, then renamed.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import shutil
import tarfile
import tempfile
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator, Optional

from . import paths

log = logging.getLogger(__name__)

_GH = "https://github.com/k2-fsa/sherpa-onnx/releases/download"

ProgressFn = Callable[[int, int], None]  # (bytes_done, bytes_total or 0)


@dataclass(frozen=True)
class ModelSpec:
    key: str
    title: str
    url: str
    filename: str  # file (or directory, for archives) inside models_dir()
    size_mb: float
    sha256: str = ""
    archive: bool = False

    @property
    def path(self) -> Path:
        return paths.models_dir() / self.filename


MODELS: dict[str, ModelSpec] = {
    m.key: m
    for m in [
        ModelSpec(
            "vad", "Voice activity detector (Silero)",
            f"{_GH}/asr-models/silero_vad.onnx", "silero_vad.onnx", 0.6,
            "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6",
        ),
        ModelSpec(
            "denoise-light", "Noise suppression, light (GTCRN)",
            f"{_GH}/speech-enhancement-models/gtcrn_simple.onnx", "gtcrn_simple.onnx", 0.5,
            "e77603ac0c23dac3227dd2d7135b3a585cbee2679048aecfa886657d3ae1b534",
        ),
        ModelSpec(
            "denoise-strong", "Noise suppression, strong (DPDFNet2)",
            f"{_GH}/speech-enhancement-models/dpdfnet2.onnx", "dpdfnet2.onnx", 10.2,
            "ce35d6025fc71df0ef10d1540e1b7916837bbfe5f6896deb744508d2cad487a9",
        ),
        ModelSpec(
            "speaker", "Speaker verification (CAM++ VoxCeleb)",
            f"{_GH}/speaker-recongition-models/3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx",
            "campplus_voxceleb_16k.onnx", 29.6,
            "98daf9bcf1c8abf3db374fec4c27a5eda7c58705bb3f180d057b085a72a88bb5",
        ),
        ModelSpec(
            "voxlock", "Voice isolation (VoxLock, int8)",
            f"{_GH}/speech-enhancement-models/sherpa-onnx-voxlock-int8.tar.bz2",
            "sherpa-onnx-voxlock-int8", 72.5,
            "bcb947f9e8676d3e963f6048b0088505c84f0843bfdc88cb26dde3264d81570b", archive=True,
        ),
    ]
}

_locks: dict[str, threading.Lock] = {k: threading.Lock() for k in MODELS}


def is_available(key: str) -> bool:
    spec = MODELS[key]
    if spec.archive:
        return spec.path.is_dir() and any(spec.path.glob("*.onnx"))
    return spec.path.is_file() and spec.path.stat().st_size > 0


def ensure(key: str, progress: Optional[ProgressFn] = None) -> Path:
    """Return the local path of model ``key``, downloading it if needed."""
    spec = MODELS[key]
    with _locks[key]:
        if is_available(key):
            return spec.path
        paths.models_dir().mkdir(parents=True, exist_ok=True)
        log.info("Downloading %s (%.1f MB) from %s", spec.title, spec.size_mb, spec.url)
        part = spec.path.with_name(spec.path.name + ".download.part")
        _download(spec.url, part, progress, spec.sha256)
        if spec.archive:
            _extract(part, spec.path)
            part.unlink(missing_ok=True)
            if not is_available(key):
                raise RuntimeError(f"Archive for {spec.title} did not contain the expected files")
        else:
            part.replace(spec.path)
        return spec.path


def _download(url: str, dest: Path, progress: Optional[ProgressFn], sha256: str) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "vaani-model-downloader"})
    digest = hashlib.sha256()
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = resp.read(1 << 16)
            if not chunk:
                break
            out.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    if sha256 and digest.hexdigest() != sha256:
        dest.unlink(missing_ok=True)
        raise RuntimeError(f"Checksum mismatch for {url}")


def _extract(archive: Path, folder: Path) -> None:
    """Unpack the directory ``folder`` from an archive. It gets its name only when it is complete,
    so an extraction that broke off (full disk, power cut) is never mistaken for the model."""
    with tempfile.TemporaryDirectory(dir=folder.parent, prefix=f".{folder.name}-") as tmp:
        with tarfile.open(archive, "r:*") as tar:
            tar.extractall(tmp, filter="data")  # rejects absolute paths, links outside, etc.
        unpacked = Path(tmp) / folder.name
        if unpacked.is_dir():
            shutil.rmtree(folder, ignore_errors=True)
            unpacked.replace(folder)


def remove(key: str) -> None:
    spec = MODELS[key]
    if spec.archive:
        shutil.rmtree(spec.path, ignore_errors=True)
    else:
        spec.path.unlink(missing_ok=True)


# --------------------------------------------------------------------------
# Whisper (faster-whisper / CTranslate2)
# --------------------------------------------------------------------------

def whisper_root() -> Path:
    return paths.models_dir() / "whisper"


def whisper_available(size: str) -> bool:
    """True if faster-whisper can load ``size`` without the network."""
    try:
        from faster_whisper.utils import download_model

        download_model(size, local_files_only=True, cache_dir=str(whisper_root()))
        return True
    except Exception:
        return False


def ensure_whisper(size: str, progress: Optional[ProgressFn] = None) -> str:
    """Download (if needed) and return the local directory of a Whisper model."""
    from faster_whisper import utils

    whisper_root().mkdir(parents=True, exist_ok=True)
    try:  # offline first: never touch the network when the model is already here
        return utils.download_model(size, local_files_only=True, cache_dir=str(whisper_root()))
    except Exception:
        log.info("Downloading Whisper model '%s' (first use)", size)
    with _report_bytes(utils, progress):
        return utils.download_model(size, cache_dir=str(whisper_root()))


@contextlib.contextmanager
def _report_bytes(utils: Any, progress: Optional[ProgressFn]) -> Iterator[None]:
    """Tell ``progress`` how far faster-whisper's downloads are; by itself it shows nothing.

    It hands Hugging Face a silent progress bar class. This one is silent too, but reports.
    There is one bar for received and one for written bytes: the one that is ahead counts."""
    silent = utils.disabled_tqdm
    done = total = 0

    class Reporter(silent):  # type: ignore[misc, valid-type]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            self.counts_bytes = kwargs.get("unit") == "B"
            self.done = 0

        def update(self, n: Optional[float] = 1) -> None:
            nonlocal done, total
            self.done += int(n or 0)
            if self.counts_bytes and progress is not None:
                done, total = max(done, self.done), max(total, int(self.total or 0))
                progress(done, total)

    if progress is not None:
        utils.disabled_tqdm = Reporter
    try:
        yield
    finally:
        utils.disabled_tqdm = silent


def voxlock_files() -> tuple[Path, Path]:
    """(enroll_model, chunk_model) inside the extracted VoxLock directory."""
    root = MODELS["voxlock"].path
    enroll = next(iter(sorted(root.glob("enroll*.onnx"))), root / "enroll.onnx")
    chunk = next(iter(sorted(root.glob("chunk*.onnx"))), root / "chunk_int8.onnx")
    return enroll, chunk
