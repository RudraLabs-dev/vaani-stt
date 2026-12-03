"""Speech recognition: local Whisper (offline) and online Whisper APIs (hybrid).

Hybrid mode tries the online provider first (faster and more accurate than a
CPU model) and falls back to the local model on any error, timeout or missing
key; after a failure it stays offline for a while instead of paying the
timeout on every phrase.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from typing import Optional

import numpy as np

from . import SAMPLE_RATE, audio, models
from .config import Settings

log = logging.getLogger(__name__)

# Phrases Whisper is known to invent on silence/noise.
_HALLUCINATIONS = {
    "thank you", "thanks for watching", "thank you for watching", "you", "bye", "bye bye",
    "subtitles by the amara org community", "please subscribe", "so", "okay", "hmm",
    "thank you very much", "i m sorry", "the end", "music", "applause", "silence",
}
_ANNOTATION = re.compile(r"\[[^\]]*\]|\([^)]*(?:music|applause|laugh|silence|noise|blank)[^)]*\)", re.IGNORECASE)


@dataclass
class Transcript:
    text: str
    language: str = ""
    provider: str = ""
    seconds: float = 0.0  # processing time


def clean_transcript(text: str, audio_seconds: float) -> str:
    text = _ANNOTATION.sub("", text).strip()
    norm = re.sub(r"[^a-z ]", " ", text.lower())
    norm = " ".join(norm.split())
    if norm in _HALLUCINATIONS and audio_seconds < 3.0:
        return ""
    return text


class LocalWhisper:
    def __init__(self, size: str, compute_type: str = "int8", threads: int = 0, beam_size: int = 1) -> None:
        self.size = size
        self.compute_type = compute_type
        self.threads = threads
        self.beam_size = max(1, beam_size)
        self._model = None
        self._lock = threading.Lock()

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        with self._lock:
            if self._model is not None:
                return
            from faster_whisper import WhisperModel

            path = models.ensure_whisper(self.size)
            self._model = WhisperModel(
                path, device="auto", compute_type=self.compute_type, cpu_threads=self.threads,
            )

    def transcribe(self, samples: np.ndarray, language: Optional[str] = None,
                   prompt: Optional[str] = None, hotwords: Optional[str] = None) -> Transcript:
        self.load()
        t0 = time.monotonic()
        with self._lock:
            segments, info = self._model.transcribe(
                samples,
                language=language,
                beam_size=self.beam_size,
                condition_on_previous_text=False,
                without_timestamps=True,
                initial_prompt=prompt or None,
                hotwords=hotwords or None,
                vad_filter=False,
                no_speech_threshold=0.6,
                log_prob_threshold=-1.0,
                compression_ratio_threshold=2.4,
                temperature=[0.0, 0.2, 0.4],
            )
            parts = [
                s.text.strip() for s in segments
                if not (s.no_speech_prob > 0.6 and s.avg_logprob < -1.0)
            ]
        text = clean_transcript(" ".join(p for p in parts if p), len(samples) / SAMPLE_RATE)
        return Transcript(text, info.language, f"offline:{self.size}", time.monotonic() - t0)


class OnlineWhisper:
    """Any OpenAI-compatible ``/audio/transcriptions`` endpoint (OpenAI, Groq, self-hosted)."""

    def __init__(self, base_url: str, model: str, api_key: str, timeout: float = 10.0, name: str = "online") -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self.name = name

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.model and self.api_key)

    def transcribe(self, samples: np.ndarray, language: Optional[str] = None,
                   prompt: Optional[str] = None) -> Transcript:
        t0 = time.monotonic()
        fields = {"model": self.model, "response_format": "json", "temperature": "0"}
        if language:
            fields["language"] = language
        if prompt:
            fields["prompt"] = prompt[-800:]
        boundary = uuid.uuid4().hex
        body = bytearray()
        for k, v in fields.items():
            body += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
        body += (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"speech.wav\"\r\n"
            "Content-Type: audio/wav\r\n\r\n"
        ).encode()
        body += audio.to_wav_bytes(samples)
        body += f"\r\n--{boundary}--\r\n".encode()
        req = urllib.request.Request(
            f"{self.base_url}/audio/transcriptions",
            data=bytes(body),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "User-Agent": "vaani",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = clean_transcript(str(data.get("text", "")).strip(), len(samples) / SAMPLE_RATE)
        return Transcript(text, str(data.get("language", "") or ""), f"online:{self.name}", time.monotonic() - t0)


class Transcriber:
    """Chooses between online and offline recognition according to settings."""

    BACKOFF_SEC = 90

    def __init__(self, settings: Settings) -> None:
        self._offline: Optional[LocalWhisper] = None
        self._wake: Optional[LocalWhisper] = None
        self._online: Optional[OnlineWhisper] = None
        self._online_down_until = 0.0
        self.last_online_error = ""
        self.update(settings)

    def update(self, settings: Settings) -> None:
        self.settings = settings
        a = settings.asr
        if self._offline is None or (self._offline.size, self._offline.compute_type, self._offline.threads) \
                != (a.offline_model, a.compute_type, a.cpu_threads):
            self._offline = LocalWhisper(a.offline_model, a.compute_type, a.cpu_threads, a.beam_size)
        self._offline.beam_size = max(1, a.beam_size)
        wake_size = settings.wake.model
        if wake_size == a.offline_model:
            self._wake = self._offline
        elif self._wake is None or self._wake.size != wake_size or self._wake is self._offline:
            self._wake = LocalWhisper(wake_size, a.compute_type, min(a.cpu_threads or 2, 2), 1)
        base, model, key = settings.online_asr_endpoint()
        self._online = OnlineWhisper(base, model, key, a.online_timeout_sec, a.online_provider)
        self._online_down_until = 0.0

    # -- helpers --------------------------------------------------------
    @property
    def language(self) -> Optional[str]:
        lang = self.settings.general.language
        return None if lang == "auto" else lang

    def online_ready(self) -> bool:
        return (
            self.settings.general.mode in ("online", "hybrid")
            and self._online is not None
            and self._online.configured
            and time.monotonic() >= self._online_down_until
        )

    def preload(self, wake: bool = False) -> None:
        if self.settings.general.mode != "online" or not (self._online and self._online.configured):
            self._offline.load()
        if wake and self._wake is not None:
            self._wake.load()

    def _prompt(self, context: str) -> str:
        vocab = self.settings.asr.vocabulary.strip()
        tail = context[-200:].strip()
        return " ".join(p for p in (vocab, tail) if p)

    # -- recognition ----------------------------------------------------
    def transcribe(self, samples: np.ndarray, context: str = "") -> Transcript:
        prompt = self._prompt(context)
        mode = self.settings.general.mode
        if self.online_ready():
            try:
                return self._online.transcribe(samples, self.language, prompt)
            except (urllib.error.URLError, OSError, ValueError, TimeoutError) as exc:
                detail = exc.read().decode(errors="replace")[:200] if isinstance(exc, urllib.error.HTTPError) else ""
                self.last_online_error = f"{exc} {detail}".strip()
                log.warning("Online recognition failed (%s); using offline model", self.last_online_error)
                self._online_down_until = time.monotonic() + self.BACKOFF_SEC
                if mode == "online":
                    raise
        elif mode == "online":
            raise RuntimeError("Online mode is selected but no online speech API key is configured")
        return self._offline.transcribe(
            samples, self.language, prompt, hotwords=self.settings.asr.vocabulary or None
        )

    def transcribe_command(self, samples: np.ndarray, hint: str) -> str:
        """Second, command-biased local pass for short phrases (see Engine)."""
        return self._offline.transcribe(samples, self.language, hotwords=hint).text

    def transcribe_wake(self, samples: np.ndarray, phrase: str) -> str:
        """Short, cheap local recognition used only to spot the wake phrase.

        The phrase is passed as *hotwords* only: as an initial prompt Whisper
        treats it as already-spoken text and drops it from "wake up, send …".
        """
        return self._wake.transcribe(samples, self.language, hotwords=phrase).text
