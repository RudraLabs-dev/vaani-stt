"""End-to-end engine tests with recorded audio instead of a microphone.

They need the downloaded models (`vaani download --all` + the 'base' Whisper
model) and are skipped otherwise.
"""

import re
import threading
import time

import numpy as np
import pytest

from vaani import SAMPLE_RATE, audio, config, models, paths, speaker
from vaani import engine as engine_mod
from vaani.engine import Engine, EngineEvents, State
from vaani.typer import Typer

WAVS = models.MODELS["voxlock"].path / "test_wavs"
pytestmark = pytest.mark.skipif(
    not (WAVS.exists() and models.is_available("vad") and models.is_available("speaker")
         and models.whisper_available("base")),
    reason="models not downloaded",
)


class FakeTyper(Typer):
    name = "fake"

    def __init__(self):
        super().__init__()
        self.out = ""

    def type_text(self, text):
        self.out += text

    def press(self, key, count=1):
        if key == "BackSpace":
            self.out = self.out[:-count]


class Recorder(EngineEvents):
    def __init__(self):
        self.typed = []
        self.notices = []
        self.event = threading.Event()

    def text_typed(self, text, info):
        self.typed.append((text, info))
        self.event.set()

    def notice(self, message, kind="info"):
        self.notices.append((kind, message))
        if "isn't yours" in message:
            self.event.set()


class FakeCapture(audio.AudioCapture):
    started = False

    def start(self):
        self.started = True

    def stop(self):
        self.started = False

    @property
    def running(self):
        return self.started


@pytest.fixture
def engine_factory(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "voice_dir", lambda: tmp_path / "voice")
    monkeypatch.setattr(audio, "create_capture", lambda backend, cb, device="": FakeCapture(cb, device))
    monkeypatch.setattr(audio, "play_sound", lambda kind: None)
    monkeypatch.setattr(engine_mod, "NO_AUDIO_SEC", float("inf"))  # tests feed audio by hand
    engines = []

    def make(**overrides):
        s = config.Settings()
        s.general.mode = "offline"
        s.general.preload_models = False
        s.general.auto_stop_silence_sec = 0
        s.grammar.engine = "rules"
        for dotted, value in overrides.items():
            section, key = dotted.split("__")
            setattr(getattr(s, section), key, value)
        events = Recorder()
        eng = Engine(s, events)
        eng._typer = FakeTyper()
        eng.start()
        engines.append(eng)
        return eng, events

    yield make
    for e in engines:
        e.shutdown()


def feed(engine, samples):
    silence = np.zeros(int(1.5 * SAMPLE_RATE), dtype=np.float32)
    data = np.concatenate([silence[:SAMPLE_RATE // 2], samples, silence])
    for i in range(0, len(data), 512):
        engine._on_audio(data[i:i + 512])


def test_dictation_types_recognised_text(engine_factory):
    eng, events = engine_factory()
    eng.start_listening()
    assert eng.state == State.LISTENING
    feed(eng, audio.read_wav(WAVS / "en-combined.wav"))
    assert events.event.wait(60), "nothing was typed"
    typed = eng._typer.out
    # The recording is unclear: which words Whisper `base` gets right depends on the processor.
    said = {"voice", "believing", "captain", "opinion", "appearance", "dairy"}
    assert len(said & set(re.findall(r"[a-z]+", typed.lower()))) >= 3 and typed[0].isupper(), typed
    eng.stop_listening()
    assert eng.state == State.OFF


def test_only_my_voice_ignores_other_speakers(engine_factory):
    me = audio.read_wav(WAVS / "en-voice-sample-f.wav")
    other = audio.read_wav(WAVS / "zh-voice-sample-m.wav")
    speaker.SpeakerVerifier().enroll([np.concatenate([me, me]), me[: int(2.2 * SAMPLE_RATE)]])

    eng, events = engine_factory(speaker__verify=True)
    eng.start_listening()
    feed(eng, other)
    assert events.event.wait(60)
    assert any("isn't yours" in m for _, m in events.notices)
    assert eng._typer.out == ""

    events.event.clear()
    feed(eng, me)
    assert events.event.wait(60)
    assert eng._typer.out.strip(), "the enrolled voice should be typed"


def _wait_for(cond, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_microphone_failure_is_reported_and_turns_off(engine_factory):
    eng, events = engine_factory()
    eng.start_listening()
    cap = eng._capture
    cap._report("pw-record: unrecognized option '--raw'")  # what the capture thread does on exit
    assert _wait_for(lambda: eng.state == State.OFF), "engine kept 'listening' to a dead microphone"
    assert eng._capture is None and not cap.started
    assert any(k == "error" and "--raw" in m for k, m in events.notices)
    eng.start_listening()  # the user can simply try again
    assert eng.state == State.LISTENING and eng._capture is not None


def test_no_audio_watchdog(engine_factory, monkeypatch):
    eng, events = engine_factory()
    monkeypatch.setattr(engine_mod, "NO_AUDIO_SEC", 0.3)
    eng.start_listening()
    assert _wait_for(lambda: eng.state == State.OFF)
    assert any(k == "error" and "no sound" in m for k, m in events.notices)


def test_muted_microphone_warning(engine_factory, monkeypatch):
    eng, events = engine_factory()
    monkeypatch.setattr(engine_mod, "SILENT_CHECK_SEC", 0.3)
    eng.start_listening()
    for _ in range(30):
        eng._on_audio(np.zeros(512, dtype=np.float32))
    assert _wait_for(lambda: any(k == "warn" and "silent" in m for k, m in events.notices))
    assert eng.state == State.LISTENING  # a warning only, dictation keeps running
