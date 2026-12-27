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
from dataclasses import dataclass, replace
from typing import Any, Optional, Sequence

import numpy as np

from . import SAMPLE_RATE, audio, languages, models, tuning
from .config import Settings

log = logging.getLogger(__name__)

# Phrases Whisper is known to invent on silence/noise.
_HALLUCINATIONS = {
    "thank you", "thanks for watching", "thank you for watching", "you", "bye", "bye bye",
    "subtitles by the amara org community", "please subscribe", "so", "okay", "hmm",
    "thank you very much", "i m sorry", "the end", "music", "applause", "silence",
}
_MAX_TOKENS = 448  # Whisper's limit for prompt and text together
_ANNOTATION = re.compile(r"\[[^\]]*\]|\([^)]*(?:music|applause|laugh|silence|noise|blank)[^)]*\)", re.IGNORECASE)
# One to six letters written six times or more in a row: Whisper got stuck ("अधीच्च्च्च्च्च्च्").
_STUCK = re.compile(r"([^\s\d!-/:-@\[-`{-~।॥–—…]{1,6}?)\1{5,}")
_REPEAT_PENALTY = 1.1  # against what is already written, when a phrase is heard again after that


@dataclass
class Transcript:
    text: str
    language: str = ""
    provider: str = ""
    seconds: float = 0.0  # processing time


def clean_transcript(text: str, audio_seconds: float) -> str:
    # "\ufffd" is half a letter: the text ended at the token limit.
    text = _STUCK.sub(r"\1", _ANNOTATION.sub("", text).replace("\ufffd", "")).strip()
    norm = re.sub(r"[^a-z ]", " ", text.lower())
    norm = " ".join(norm.split())
    if norm in _HALLUCINATIONS and audio_seconds < 3.0:
        return ""
    return text


def _load_whisper(path: str, compute_type: str, threads: int) -> Any:
    from faster_whisper import WhisperModel

    class PhraseWhisper(WhisperModel):
        """Keeps the encoded form of the last phrase: detecting the language, writing the text
        and the second pass for commands all start from it, and it is most of the work."""

        _last: Optional[tuple[np.ndarray, Any]] = None

        def encode(self, features: np.ndarray) -> Any:
            if self._last is None or not np.array_equal(self._last[0], features):
                self._last = (features.copy(), super().encode(features))
            return self._last[1]

    return PhraseWhisper(path, device="auto", compute_type=compute_type, cpu_threads=threads)


class LocalWhisper:
    def __init__(self, size: str, compute_type: str = "int8", threads: int = 0, beam_size: int = 1) -> None:
        self.size = size
        self.compute_type = compute_type
        self.threads = threads
        self.beam_size = max(1, beam_size)
        self._model: Any = None  # faster_whisper.WhisperModel
        self._lock = threading.Lock()
        self._foreign: dict[tuple[str, ...], list[int]] = {}  # languages -> tokens never to write

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        with self._lock:
            if self._model is not None:
                return
            self._model = _load_whisper(models.ensure_whisper(self.size), self.compute_type, self.threads)

    def _detect_language(self, samples: np.ndarray, spoken: Sequence[str]) -> str:
        """The most likely one of the languages the user speaks."""
        if len(spoken) == 1:
            return spoken[0]
        if not self._model.model.is_multilingual:  # distil-small.en
            return "en"
        from faster_whisper.audio import pad_or_trim

        # Cut exactly as transcribe() does it, so that the encoded phrase is used again there.
        features = pad_or_trim(self._model.feature_extractor(samples)[..., :-1])
        found = {name[2:-2]: p for name, p in self._model.model.detect_language(self._model.encode(features))[0]}
        return max(spoken, key=lambda code: found.get(code, 0.0))

    def _token_limit(self, seconds: float, language: str, *hints: Optional[str]) -> Optional[int]:
        """The most tokens a phrase can hold, with room to spare. On noise Whisper can repeat
        itself until its own limit, which takes many seconds on a slow computer.

        None (its own limit) if the phrase, the prompt and the hotwords may need all of that."""
        # Whisper has few whole words of the languages with their own letters: one letter of
        # Hindi often takes two or three tokens.
        limit = 30 + round((25 if languages.uses_latin(language) else 60) * seconds)
        half = _MAX_TOKENS // 2
        used = sum(min(half, len(self._model.hf_tokenizer.encode(h).ids)) for h in hints if h)
        return limit if used + limit <= _MAX_TOKENS - 8 else None

    def _foreign_tokens(self, spoken: Sequence[str]) -> list[int]:
        key = tuple(spoken)
        if key not in self._foreign:
            vocab = self._model.hf_tokenizer.get_vocab(with_added_tokens=False)
            self._foreign[key] = languages.foreign_tokens(vocab, spoken)
        return self._foreign[key]

    def transcribe(self, samples: np.ndarray, spoken: Sequence[str],
                   prompt: Optional[str] = None, hotwords: Optional[str] = None) -> Transcript:
        self.load()
        t0 = time.monotonic()
        seconds = len(samples) / SAMPLE_RATE
        with self._lock:
            language = self._detect_language(samples, spoken)
            options: dict[str, Any] = dict(
                language=language,
                suppress_tokens=[-1, *self._foreign_tokens(spoken)],
                max_new_tokens=self._token_limit(seconds, language, prompt, hotwords),
                beam_size=self.beam_size,
                condition_on_previous_text=False,
                without_timestamps=True,
                initial_prompt=prompt or None,
                hotwords=hotwords or None,
                vad_filter=False,
                no_speech_threshold=0.6,
                log_prob_threshold=-1.0,
                compression_ratio_threshold=2.4 if languages.uses_latin(language) else 2.8,
                temperature=[0.0, 0.2, 0.4],
            )
            text, info = self._write(samples, options)
            if _STUCK.search(text):
                # The rest of the sentence is lost. Not for every phrase: people do repeat words.
                again, _ = self._write(samples, {**options, "repetition_penalty": _REPEAT_PENALTY, "temperature": 0.0})
                if len(_STUCK.sub(r"\1", again)) > len(_STUCK.sub(r"\1", text)):
                    text = again
        text = clean_transcript(languages.drop_foreign_words(text, spoken), seconds)
        return Transcript(text, info.language, f"offline:{self.size}", time.monotonic() - t0)

    def _write(self, samples: np.ndarray, options: dict[str, Any]) -> tuple[str, Any]:
        segments, info = self._model.transcribe(samples, **options)
        parts = [
            s.text.strip() for s in segments
            if not (s.no_speech_prob > 0.6 and s.avg_logprob < -1.0)
        ]
        return " ".join(p for p in parts if p), info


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
        a = settings.asr
        self._offline = LocalWhisper(tuning.usable_model(a), a.compute_type, tuning.threads(a), a.beam_size)
        self._wake = self._offline
        self.last_online_error = ""
        self.update(settings)

    def update(self, settings: Settings) -> None:
        self.settings = settings
        a = settings.asr
        size, threads = tuning.usable_model(a), tuning.threads(a)
        if (self._offline.size, self._offline.compute_type, self._offline.threads) \
                != (size, a.compute_type, threads):
            self._offline = LocalWhisper(size, a.compute_type, threads, a.beam_size)
        self._offline.beam_size = max(1, a.beam_size)
        wake_size = settings.wake.model
        if wake_size == size:
            self._wake = self._offline
        elif self._wake is self._offline or (self._wake.size, self._wake.compute_type) != (wake_size, a.compute_type):
            self._wake = LocalWhisper(wake_size, a.compute_type, min(threads or 2, 2), 1)
        base, model, key = settings.online_asr_endpoint()
        self._online = OnlineWhisper(base, model, key, a.online_timeout_sec, a.online_provider)
        self._online_down_until = 0.0

    # -- helpers --------------------------------------------------------
    def online_ready(self) -> bool:
        return (
            self.settings.general.mode in ("online", "hybrid")
            and self._online.configured
            and time.monotonic() >= self._online_down_until
        )

    def preload(self, wake: bool = False) -> None:
        if self.settings.general.mode != "online" or not self._online.configured:
            self._offline.load()
        if wake:
            self._wake.load()

    def _prompt(self, context: str) -> str:
        vocab = self.settings.asr.vocabulary.strip()
        tail = context[-200:].strip()
        return " ".join(p for p in (vocab, tail) if p)

    # -- recognition ----------------------------------------------------
    def transcribe(self, samples: np.ndarray, context: str = "") -> Transcript:
        prompt = self._prompt(context)
        spoken = self.settings.spoken_languages()
        mode = self.settings.general.mode
        if self.online_ready():
            try:
                result = self._online.transcribe(samples, spoken[0] if len(spoken) == 1 else None, prompt)
                kept = languages.drop_foreign_words(result.text, spoken)
                if kept == result.text or mode == "online":
                    return replace(result, text=kept)
                log.info("Online recognition answered in another script; using the offline model")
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
            samples, spoken, prompt, hotwords=self.settings.asr.vocabulary or None
        )

    def transcribe_command(self, samples: np.ndarray, hint: str) -> str:
        """Second, command-biased local pass for short phrases (see Engine)."""
        return self._offline.transcribe(samples, self.settings.spoken_languages(), hotwords=hint).text

    def transcribe_wake(self, samples: np.ndarray, phrase: str) -> str:
        """Short, cheap local recognition used only to spot the wake phrase.

        The phrase is passed as *hotwords* only: as an initial prompt Whisper
        treats it as already-spoken text and drops it from "wake up, send …".
        """
        return self._wake.transcribe(samples, self.settings.spoken_languages(), hotwords=phrase).text
