"""Streaming noise suppression and phrase (voice activity) detection."""

from __future__ import annotations

import logging
from collections import deque
from typing import Optional

import numpy as np

from . import SAMPLE_RATE, models

log = logging.getLogger(__name__)


class StreamingDenoiser:
    """Real-time neural noise suppression on the microphone stream.

    ``light`` uses GTCRN (~6% of one core), ``strong`` uses DPDFNet2 (~25%).
    """

    def __init__(self, level: str = "light", threads: int = 1) -> None:
        self.level = level
        self._impl = None
        if level == "off":
            return
        import sherpa_onnx as so

        key = "denoise-strong" if level == "strong" else "denoise-light"
        path = str(models.ensure(key))
        mc = so.OfflineSpeechDenoiserModelConfig(num_threads=threads, provider="cpu")
        if level == "strong":
            mc.dpdfnet = so.OfflineSpeechDenoiserDpdfNetModelConfig(model=path)
        else:
            mc.gtcrn = so.OfflineSpeechDenoiserGtcrnModelConfig(model=path)
        self._impl = so.OnlineSpeechDenoiser(so.OnlineSpeechDenoiserConfig(model=mc))

    def process(self, chunk: np.ndarray) -> np.ndarray:
        if self._impl is None:
            return chunk
        out = self._impl(chunk, SAMPLE_RATE)
        return np.asarray(out.samples, dtype=np.float32)

    def reset(self) -> None:
        if self._impl is not None:
            self._impl.reset()


class PhraseDetector:
    """Silero VAD that cuts the stream into phrases (speech between pauses).

    Keeps a rolling buffer so each phrase gets a little audio before and after
    the detected speech; Silero tends to clip the first consonant otherwise.
    """

    PRE_ROLL = int(0.25 * SAMPLE_RATE)
    POST_ROLL = int(0.10 * SAMPLE_RATE)
    BUFFER_SEC = 45

    def __init__(self, threshold: float = 0.5, end_silence_ms: int = 700, max_phrase_sec: float = 20) -> None:
        import sherpa_onnx as so

        cfg = so.VadModelConfig()
        cfg.silero_vad.model = str(models.ensure("vad"))
        cfg.silero_vad.threshold = float(threshold)
        cfg.silero_vad.min_silence_duration = max(0.15, end_silence_ms / 1000.0)
        cfg.silero_vad.min_speech_duration = 0.25
        cfg.silero_vad.max_speech_duration = float(max_phrase_sec)
        cfg.silero_vad.window_size = 512
        cfg.sample_rate = SAMPLE_RATE
        cfg.num_threads = 1
        self._vad = so.VoiceActivityDetector(cfg, buffer_size_in_seconds=self.BUFFER_SEC + 15)
        self._chunks: deque[np.ndarray] = deque()
        self._buf_start = 0  # absolute sample index of the first buffered sample
        self._buf_len = 0
        self._total = 0

    @property
    def speech_active(self) -> bool:
        return bool(self._vad.is_speech_detected())

    def accept(self, samples: np.ndarray) -> list[np.ndarray]:
        if samples.size == 0:
            return []
        self._chunks.append(samples)
        self._buf_len += samples.size
        self._total += samples.size
        limit = self.BUFFER_SEC * SAMPLE_RATE
        while self._buf_len - self._chunks[0].size > limit:
            dropped = self._chunks.popleft()
            self._buf_len -= dropped.size
            self._buf_start += dropped.size
        self._vad.accept_waveform(samples)
        return self._drain()

    def flush(self) -> list[np.ndarray]:
        self._vad.flush()
        phrases = self._drain()
        self.reset()
        return phrases

    def reset(self) -> None:
        self._vad.reset()
        self._chunks.clear()
        self._buf_start = self._buf_len = self._total = 0

    def _drain(self) -> list[np.ndarray]:
        phrases = []
        while not self._vad.empty():
            seg = self._vad.front
            start, n = int(seg.start), len(seg.samples)
            padded = self._slice(start - self.PRE_ROLL, start + n + self.POST_ROLL)
            phrases.append(padded if padded is not None else np.asarray(seg.samples, dtype=np.float32))
            self._vad.pop()
        return phrases

    def _slice(self, begin: int, end: int) -> Optional[np.ndarray]:
        begin = max(begin, self._buf_start)
        end = min(end, self._buf_start + self._buf_len)
        if end <= begin:
            return None
        buf = np.concatenate(list(self._chunks)) if len(self._chunks) > 1 else self._chunks[0]
        if len(self._chunks) > 1:  # keep one contiguous array to make later slices cheap
            self._chunks.clear()
            self._chunks.append(buf)
        return buf[begin - self._buf_start:end - self._buf_start].copy()
