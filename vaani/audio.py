"""Microphone capture, device listing, feedback sounds and WAV helpers.

Capture backends
  * ``pipewire``    – spawns ``pw-record`` (ships with every PipeWire desktop,
                       i.e. Ubuntu 22.10+); no extra system packages needed.
  * ``pulse``       – spawns ``parec`` (pulseaudio-utils); for PulseAudio desktops
                       such as Ubuntu 22.04, also works on PipeWire via pipewire-pulse.
  * ``sounddevice`` – PortAudio; needs the ``libportaudio2`` system package.
All backends deliver mono float32 chunks at 16 kHz. "auto" asks the running
sound server which one fits: on Ubuntu 22.04 ``pw-record`` is installed but
PipeWire does not handle audio there, so picking it by presence alone records nothing.
"""

from __future__ import annotations

import functools
import io
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import wave
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np

from . import SAMPLE_RATE, paths

log = logging.getLogger(__name__)

ChunkCallback = Callable[[np.ndarray], None]
CHUNK_SAMPLES = 512  # 32 ms, the Silero VAD window size


ErrorCallback = Callable[[str], None]


class AudioCapture(ABC):
    def __init__(self, on_chunk: ChunkCallback, device: str = "",
                 on_error: Optional[ErrorCallback] = None) -> None:
        self.on_chunk = on_chunk
        self.device = device
        self.on_error = on_error  # called (from the capture thread) if the mic stops by itself
        self.error: Optional[str] = None

    @classmethod
    def available(cls) -> bool:
        """True if this backend can record on this computer."""
        return True

    @abstractmethod
    def start(self) -> None: ...

    @abstractmethod
    def stop(self) -> None: ...

    @property
    @abstractmethod
    def running(self) -> bool: ...

    def _report(self, message: str) -> None:
        self.error = message
        log.error("Microphone capture stopped: %s", message)
        if self.on_error:
            try:
                self.on_error(message)
            except Exception:
                log.exception("Microphone error handler failed")


@functools.lru_cache(maxsize=1)
def _pw_record_has_raw() -> bool:
    """PipeWire >= 1.2 needs --raw for headerless stdout; 1.0 (Ubuntu 24.04) rejects it
    and already writes raw PCM to stdout."""
    try:
        out = subprocess.run(["pw-record", "--help"], capture_output=True, text=True, timeout=5, check=False)
        return "--raw" in (out.stdout + out.stderr)
    except (OSError, subprocess.SubprocessError):
        return False


def _first_line(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return ""


def _c_env() -> dict:
    """Untranslated tool output (pactl prints localized labels otherwise)."""
    return {**os.environ, "LC_ALL": "C"}


@functools.lru_cache(maxsize=1)
def sound_server() -> str:
    """'pipewire', 'pulseaudio' or '' (unknown) — the server that handles audio."""
    if shutil.which("pactl"):
        try:
            out = subprocess.run(["pactl", "info"], capture_output=True, text=True, timeout=5, env=_c_env(),
                                 check=False).stdout
            m = re.search(r"^Server Name:\s*(.+)$", out, re.MULTILINE)
            if m:
                return "pipewire" if "pipewire" in m.group(1).lower() else "pulseaudio"
        except (OSError, subprocess.SubprocessError):
            log.debug("pactl info failed", exc_info=True)
    return ""


class _SubprocessCapture(AudioCapture):
    """A recorder program writing 16 kHz mono s16 PCM to stdout."""

    program = ""

    def __init__(self, on_chunk: ChunkCallback, device: str = "",
                 on_error: Optional[ErrorCallback] = None) -> None:
        super().__init__(on_chunk, device, on_error)
        self._proc: Optional[subprocess.Popen] = None
        self._thread: Optional[threading.Thread] = None
        self._stopping = False

    @classmethod
    def available(cls) -> bool:
        return shutil.which(cls.program) is not None

    def _command(self) -> list[str]:
        raise NotImplementedError

    def start(self) -> None:
        if self.running:
            return
        cmd = self._command()
        self._stopping = False
        self.error = None
        # stderr goes to a file: an unread pipe could fill up and stall the recorder
        errlog = tempfile.TemporaryFile()
        self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errlog, bufsize=0)
        self._thread = threading.Thread(target=self._reader, args=(self._proc, errlog),
                                        name=self.program, daemon=True)
        self._thread.start()

    @staticmethod
    def _read_exact(stream, n: int) -> bytes:
        data = b""
        while len(data) < n:
            part = stream.read(n - len(data))
            if not part:
                break
            data += part
        return data

    def _skip_header(self, stream, first: bytes) -> tuple[bytes, str]:
        """Handle a container header if this pw-record version writes one.
        Returns (leftover audio bytes, numpy dtype)."""
        if first[:4] in (b".snd", b"dns.") and len(first) >= 24:
            # Sun AU (libsndfile): ".snd" = big-endian, "dns." = little-endian header and samples
            big = first[:4] == b".snd"
            dtype = ">i2" if big else "<i2"
            offset = int.from_bytes(first[4:8], "big" if big else "little")
            if offset > len(first):
                self._read_exact(stream, offset - len(first))
                return b"", dtype
            return first[offset:], dtype
        if first.startswith(b"RIFF"):  # WAV: walk chunks up to "data"
            buf = first[12:]
            while True:
                while len(buf) < 8:
                    more = stream.read(64)
                    if not more:
                        return b"", "<i2"
                    buf += more
                cid, size = buf[:4], int.from_bytes(buf[4:8], "little")
                buf = buf[8:]
                if cid == b"data":
                    return buf, "<i2"
                if len(buf) < size:
                    self._read_exact(stream, size - len(buf))
                    buf = b""
                else:
                    buf = buf[size:]
        return first, "<i2"

    def _reader(self, proc: subprocess.Popen, errlog) -> None:
        try:
            self._pump(proc)
        finally:
            code: Optional[int] = None
            try:
                code = proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                log.debug("%s is still running", self.program)
            if proc.stdout is not None:
                proc.stdout.close()
            errlog.seek(0)
            err = errlog.read().decode(errors="replace")
            errlog.close()
            if err.strip():
                log.debug("%s stderr: %s", self.program, err.strip())
            if not self._stopping:
                self._report(_first_line(err) or f"{self.program} exited (code {code})")

    def _pump(self, proc: subprocess.Popen) -> None:
        assert proc.stdout is not None
        need = CHUNK_SAMPLES * 2
        first = self._read_exact(proc.stdout, 64)
        buf, dtype = self._skip_header(proc.stdout, first) if first else (b"", "<i2")
        while True:
            if len(buf) >= need:
                chunk = np.frombuffer(buf[:need], dtype=dtype).astype(np.float32) / 32768.0
                buf = buf[need:]
                try:
                    self.on_chunk(chunk)
                except Exception:  # never let a consumer bug kill the capture thread
                    log.exception("Audio consumer failed")
                continue
            data = proc.stdout.read(need - len(buf))
            if not data:
                break
            buf += data

    def stop(self) -> None:
        self._stopping = True
        proc, self._proc = self._proc, None
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
        thread, self._thread = self._thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2)

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None


class PipeWireCapture(_SubprocessCapture):
    program = "pw-record"

    def _command(self) -> list[str]:
        cmd = ["pw-record"]
        if _pw_record_has_raw():
            cmd.append("--raw")
        cmd += [
            "--rate", str(SAMPLE_RATE), "--channels", "1", "--format", "s16",
            "--properties", '{ "application.name": "Vaani", "media.role": "Communication" }',
        ]
        if self.device:
            cmd += ["--target", self.device]
        cmd.append("-")
        return cmd


class PulseCapture(_SubprocessCapture):
    program = "parec"

    def _command(self) -> list[str]:
        cmd = ["parec", "--raw", "--format=s16le", f"--rate={SAMPLE_RATE}", "--channels=1",
               "--latency-msec=30", "--client-name=Vaani", "--stream-name=Voice typing",
               "--property=media.role=phone"]
        if self.device:
            cmd.append(f"--device={self.device}")
        return cmd


class SoundDeviceCapture(AudioCapture):
    def __init__(self, on_chunk: ChunkCallback, device: str = "",
                 on_error: Optional[ErrorCallback] = None) -> None:
        super().__init__(on_chunk, device, on_error)
        self._stream: Any = None  # sounddevice.InputStream

    @classmethod
    def available(cls) -> bool:
        try:
            import sounddevice  # noqa: F401

            return True
        except Exception:  # not installed, no libportaudio, or its own error without a sound server
            return False

    def start(self) -> None:
        import sounddevice as sd

        if self._stream is not None:
            return
        device = int(self.device) if self.device.isdigit() else (self.device or None)

        def callback(indata, frames, time_info, status):  # noqa: ARG001
            try:
                self.on_chunk(indata[:, 0].copy())
            except Exception:
                log.exception("Audio consumer failed")

        self._stream = sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32",
            blocksize=CHUNK_SAMPLES, device=device, callback=callback,
        )
        self._stream.start()

    def stop(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            stream.stop()
            stream.close()

    @property
    def running(self) -> bool:
        return self._stream is not None and self._stream.active


_CAPTURES: dict[str, type[AudioCapture]] = {
    "pipewire": PipeWireCapture, "pulse": PulseCapture, "sounddevice": SoundDeviceCapture,
}
_INSTALL_HINT = {
    "pipewire": "pw-record is missing (sudo apt install pipewire-bin)",
    "pulse": "parec is missing (sudo apt install pulseaudio-utils)",
    "sounddevice": "PortAudio is not installed (sudo apt install libportaudio2)",
}


def resolve_backend(backend: str = "auto") -> str:
    """The capture backend "auto" (or a fixed choice) means on this system."""
    if backend in _CAPTURES:
        return backend
    server = sound_server()
    if server == "pulseaudio":
        order = ["pulse", "sounddevice"]
    elif server == "pipewire":
        order = ["pipewire", "pulse", "sounddevice"]
    else:  # no pactl: PipeWire-only systems usually still have pw-record
        order = ["pipewire", "sounddevice", "pulse"]
    for name in order:
        if _CAPTURES[name].available():
            return name
    raise RuntimeError("No microphone backend found: install pulseaudio-utils (parec), "
                       "PipeWire (pw-record) or libportaudio2")


def create_capture(backend: str, on_chunk: ChunkCallback, device: str = "",
                   on_error: Optional[ErrorCallback] = None) -> AudioCapture:
    name = resolve_backend(backend)
    cls = _CAPTURES[name]
    if not cls.available():
        raise RuntimeError(_INSTALL_HINT[name])
    return cls(on_chunk, device, on_error)


def record(seconds: float, backend: str = "auto", device: str = "") -> np.ndarray:
    """Record ``seconds`` of audio synchronously. Raises RuntimeError if the
    microphone fails or delivers nothing."""
    chunks: list[np.ndarray] = []
    failed = threading.Event()
    errors: list[str] = []

    def on_error(message: str) -> None:
        errors.append(message)
        failed.set()

    cap = create_capture(backend, chunks.append, device, on_error)
    cap.start()
    try:
        failed.wait(seconds)
    finally:
        cap.stop()
    if errors:
        raise RuntimeError(errors[0])
    if not chunks:
        raise RuntimeError(f"no sound arrived from the microphone in {seconds:.0f} s")
    return np.concatenate(chunks)


def list_input_devices(backend: str = "auto") -> list[tuple[str, str]]:
    """[(device id, human label)] — the id is what goes into settings.audio.device."""
    devices: list[tuple[str, str]] = []
    try:
        backend = resolve_backend(backend)
    except RuntimeError:
        return devices
    if backend == "pulse":
        return _pulse_sources()
    if backend == "pipewire" and shutil.which("pw-dump"):
        try:
            out = subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=5, check=False).stdout
            for obj in json.loads(out or "[]"):
                props = (obj.get("info") or {}).get("props") or {}
                if props.get("media.class") == "Audio/Source" and props.get("node.name"):
                    devices.append((props["node.name"], props.get("node.description") or props["node.name"]))
        except (OSError, ValueError, subprocess.SubprocessError):
            log.debug("pw-dump failed", exc_info=True)
        if devices:
            return devices
        return _pulse_sources()  # same device names (node.name) through pipewire-pulse
    if backend == "sounddevice" and SoundDeviceCapture.available():
        import sounddevice as sd

        for idx, dev in enumerate(sd.query_devices()):
            if dev.get("max_input_channels", 0) > 0:
                devices.append((str(idx), dev["name"]))
    return devices


def _pulse_sources() -> list[tuple[str, str]]:
    """Input devices from `pactl list sources` (works on PulseAudio and pipewire-pulse)."""
    if not shutil.which("pactl"):
        return []
    try:
        out = subprocess.run(["pactl", "list", "sources"], capture_output=True, text=True,
                             timeout=5, env=_c_env(), check=False).stdout
    except (OSError, subprocess.SubprocessError):
        log.debug("pactl list sources failed", exc_info=True)
        return []
    return parse_pactl_sources(out)


def parse_pactl_sources(text: str) -> list[tuple[str, str]]:
    devices = []
    for block in re.split(r"^Source #\d+", text, flags=re.MULTILINE)[1:]:
        name = re.search(r"^\s*Name:\s*(.+)$", block, re.MULTILINE)
        desc = re.search(r"^\s*Description:\s*(.+)$", block, re.MULTILINE)
        monitor = re.search(r"^\s*Monitor of Sink:\s*(.+)$", block, re.MULTILINE)
        if not name or name.group(1).endswith(".monitor") or (monitor and monitor.group(1).strip() != "n/a"):
            continue  # speaker loopbacks are not microphones
        devices.append((name.group(1).strip(), (desc.group(1) if desc else name.group(1)).strip()))
    return devices


# --------------------------------------------------------------------------
# Signal helpers
# --------------------------------------------------------------------------

def rms_db(samples: np.ndarray) -> float:
    if samples.size == 0:
        return -100.0
    rms = float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))
    return 20.0 * np.log10(max(rms, 1e-9))


def normalize(samples: np.ndarray, target_peak: float = 0.7, max_gain: float = 10.0) -> np.ndarray:
    peak = float(np.max(np.abs(samples))) if samples.size else 0.0
    if peak < 1e-4:
        return samples
    gain = min(target_peak / peak, max_gain)
    return (samples * gain).astype(np.float32) if gain > 1.05 or gain < 0.95 else samples


def to_wav_bytes(samples: np.ndarray, rate: int = SAMPLE_RATE) -> bytes:
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
    bio = io.BytesIO()
    with wave.open(bio, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return bio.getvalue()


def write_wav(path: Path, samples: np.ndarray, rate: int = SAMPLE_RATE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(to_wav_bytes(samples, rate))


def read_wav(path: Path, rate: int = SAMPLE_RATE) -> np.ndarray:
    """Read a PCM WAV file as mono float32 resampled to ``rate``."""
    with wave.open(str(path), "rb") as w:
        sr, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if width == 2:
        data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif width == 4:
        data = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    elif width == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        raise ValueError(f"Unsupported sample width {width}")
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    if sr != rate and data.size:
        n = int(round(data.size * rate / sr))
        data = np.interp(np.linspace(0, data.size - 1, n), np.arange(data.size), data).astype(np.float32)
    return np.ascontiguousarray(data, dtype=np.float32)


# --------------------------------------------------------------------------
# Feedback sounds (like the Windows voice typing chime)
# --------------------------------------------------------------------------

_TONES = {
    "start": [(660, 0.07), (880, 0.09)],
    "stop": [(880, 0.07), (587, 0.09)],
    "wake": [(784, 0.06), (988, 0.06), (1175, 0.08)],
    "error": [(330, 0.15)],
}


def _tone_file(kind: str) -> Path:
    path = paths.state_dir() / "sounds" / f"{kind}.wav"
    if not path.exists():
        rate = 22050
        parts = []
        for freq, dur in _TONES[kind]:
            t = np.arange(int(rate * dur)) / rate
            env = np.minimum(1.0, np.minimum(t, dur - t) / 0.012)  # click-free fade in/out
            parts.append(0.25 * np.sin(2 * np.pi * freq * t) * env)
        write_wav(path, np.concatenate(parts).astype(np.float32), rate)
    return path


def play_sound(kind: str) -> None:
    """Play a short chime without blocking. Silently does nothing if no player exists."""
    player = next((p for p in ("pw-play", "paplay", "aplay") if shutil.which(p)), None)
    if not player or kind not in _TONES:
        return
    try:
        args = [player, str(_tone_file(kind))]
        if player == "aplay":
            args.insert(1, "-q")
        subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        log.debug("Could not play sound", exc_info=True)
