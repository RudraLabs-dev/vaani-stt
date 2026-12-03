"""Hands-free scenario: wake phrase, dictation commands, stop phrase.

Speech is synthesised with the system espeak-ng library (no speakers or mic
involved). Skipped when libespeak-ng or the models are missing.
"""

import ctypes
import ctypes.util
import time

import numpy as np
import pytest

from vaani import SAMPLE_RATE, audio, config, models
from vaani import engine as engine_mod
from vaani.engine import Engine, State

from test_engine import FakeCapture, FakeTyper, Recorder

_LIB = ctypes.util.find_library("espeak-ng")
pytestmark = pytest.mark.skipif(
    not (_LIB and models.is_available("vad") and models.whisper_available("base")
         and models.whisper_available("tiny")),
    reason="needs libespeak-ng and downloaded models",
)


def synth(text: str) -> np.ndarray:
    lib = ctypes.CDLL(_LIB)
    rate = lib.espeak_Initialize(2, 0, None, 0)  # AUDIO_OUTPUT_SYNCHRONOUS
    buf: list[int] = []
    cb_type = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.POINTER(ctypes.c_short), ctypes.c_int, ctypes.c_void_p)

    @cb_type
    def cb(wav, n, _events):
        if wav and n > 0:
            buf.extend(wav[:n])
        return 0

    lib.espeak_SetSynthCallback(cb)
    lib.espeak_SetVoiceByName(b"en-us")
    lib.espeak_SetParameter(1, 150, 0)
    data = text.encode()
    lib.espeak_Synth(data, len(data) + 1, 0, 1, 0, 1, None, None)
    lib.espeak_Synchronize()
    x = np.array(buf, dtype=np.float32) / 32768.0
    n = int(round(len(x) * SAMPLE_RATE / rate))
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


class BusyRecorder(Recorder):
    is_busy = False

    def busy(self, busy):
        self.is_busy = busy


def test_wake_phrase_and_voice_commands(monkeypatch):
    monkeypatch.setattr(audio, "create_capture", lambda backend, cb, device="": FakeCapture(cb, device))
    monkeypatch.setattr(audio, "play_sound", lambda kind: None)
    monkeypatch.setattr(engine_mod, "NO_AUDIO_SEC", float("inf"))
    s = config.Settings()
    s.general.mode = "offline"
    s.general.preload_models = False
    s.general.auto_stop_silence_sec = 0
    s.grammar.engine = "rules"
    s.wake.enabled = True
    events = BusyRecorder()
    eng = Engine(s, events)
    eng._typer = FakeTyper()
    eng.start()

    def say(text):
        silence = np.zeros(int(1.2 * SAMPLE_RATE), np.float32)
        data = np.concatenate([silence[: SAMPLE_RATE // 2], synth(text), silence])
        for i in range(0, len(data), 512):
            eng._on_audio(data[i:i + 512])
        deadline = time.time() + 40
        time.sleep(0.5)
        while time.time() < deadline:
            time.sleep(0.2)
            if eng._task_q.empty() and eng._audio_q.empty() and not events.is_busy:
                time.sleep(0.4)
                if eng._task_q.empty() and not events.is_busy:
                    return

    try:
        assert eng.state == State.SLEEPING
        say("I had a very nice breakfast this morning.")
        assert eng.state == State.SLEEPING, "woke up on unrelated speech"
        say("Wake up.")
        assert eng.state == State.LISTENING
        say("I think the meeting is at four o'clock.")
        assert "meeting" in eng._typer.out
        say("new line")
        assert eng._typer.out.endswith("\n")
        before = eng._typer.out
        say("Please call me tomorrow.")
        assert len(eng._typer.out) > len(before)
        say("delete that")
        assert eng._typer.out == before
        say("stop listening")
        assert eng.state == State.SLEEPING, f"heard: {[i['raw'] for _, i in events.typed[-2:]]}"
        say("Wake up, please send the report to the team today.")
        assert eng.state == State.LISTENING
        assert "report" in eng._typer.out.lower(), "words after the wake phrase should be typed"
    finally:
        eng.shutdown()
