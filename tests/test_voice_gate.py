"""'Only my voice' with the wake phrase and dictation, without models.

The speaker verifier, voice isolation and Whisper are replaced by fakes, so these
tests check only the engine's decisions.
"""

from types import SimpleNamespace

import numpy as np
import pytest

from vaani import SAMPLE_RATE, audio, config, speaker
from vaani.engine import Engine, EngineEvents, State, _Phrase
from vaani.typer import Typer


class FakeTyper(Typer):
    name = "fake"

    def __init__(self):
        super().__init__()
        self.out = ""

    def type_text(self, text):
        self.out += text

    def press(self, key, count=1):
        pass


class Events(EngineEvents):
    def __init__(self):
        self.notices = []

    def notice(self, message, kind="info"):
        self.notices.append((kind, message))

    def warnings(self):
        return [m for k, m in self.notices if k == "warn"]


class FakeVerifier:
    def __init__(self, score):
        self.score = score
        self.calls = 0

    def verify(self, samples, threshold):
        self.calls += 1
        return self.score >= threshold, self.score


class FakeIsolator:
    def __init__(self, attenuation):
        self.attenuation = attenuation
        self.calls = 0

    def isolate(self, samples):
        self.calls += 1
        return samples * 0.5, self.attenuation


@pytest.fixture
def make(monkeypatch):
    monkeypatch.setattr(speaker, "is_enrolled", lambda: True)
    monkeypatch.setattr(audio, "play_sound", lambda kind: None)

    def make(heard="", score=0.6, attenuation=0.0, verify=True, isolate=True):
        s = config.Settings()
        s.general.mode = "offline"
        s.grammar.engine = "rules"
        s.wake.enabled = True
        s.speaker.verify, s.speaker.isolate = verify, isolate
        events = Events()
        eng = Engine(s, events)  # not started: no threads, no microphone
        eng._state = State.SLEEPING
        eng._typer = FakeTyper()
        eng._verifier = FakeVerifier(score)
        eng._isolator = FakeIsolator(attenuation)
        eng.transcribed = []

        def transcribe(samples, context):
            eng.transcribed.append(samples)
            return SimpleNamespace(text=heard, language="en", provider="offline:test", seconds=0.1)

        eng._transcriber = SimpleNamespace(transcribe_wake=lambda samples, phrase: heard,
                                           transcribe=transcribe,
                                           transcribe_command=lambda samples, hint: "")
        return eng, events

    return make


def phrase(state, seconds=1.0):
    t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    return _Phrase((0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32), state)


def test_wake_phrase_wakes_without_voice_isolation(make):
    eng, events = make(heard="Wake up.", score=0.45, attenuation=30.0)
    eng._handle_phrase(phrase(State.SLEEPING))
    assert eng.state == State.LISTENING
    assert eng._isolator.calls == 0, "isolation removes your own voice from short phrases"


def test_rejected_wake_phrase_is_reported(make):
    eng, events = make(heard="Wake up.", score=0.09)
    eng._handle_phrase(phrase(State.SLEEPING))
    eng._handle_phrase(phrase(State.SLEEPING))
    assert eng.state == State.SLEEPING
    warnings = events.warnings()
    assert len(warnings) == 1, "the warning is not repeated for every attempt"
    assert "register your voice again" in warnings[0]


def test_other_speech_while_waiting_skips_the_voice_check(make):
    eng, events = make(heard="I had a nice breakfast.", score=0.09)
    eng._handle_phrase(phrase(State.SLEEPING))
    assert eng.state == State.SLEEPING
    assert eng._verifier.calls == 0
    assert not events.warnings()


def test_verified_phrase_is_kept_when_isolation_removes_it(make):
    eng, _ = make(heard="Please call me tomorrow.", score=0.6, attenuation=30.0)
    eng._state = State.LISTENING
    p = phrase(State.LISTENING)
    eng._handle_phrase(p)
    assert "call me tomorrow" in eng._typer.out
    assert np.array_equal(eng.transcribed[0], audio.normalize(p.samples)), "original audio, not isolated"


def test_isolation_alone_still_drops_other_voices(make):
    eng, _ = make(heard="Please call me tomorrow.", attenuation=30.0, verify=False)
    eng._state = State.LISTENING
    eng._handle_phrase(phrase(State.LISTENING))
    assert eng._typer.out == ""


def test_repeated_rejections_while_dictating_are_reported_once(make):
    eng, events = make(heard="Please call me tomorrow.", score=0.1)
    eng._state = State.LISTENING
    for _ in range(5):
        eng._handle_phrase(phrase(State.LISTENING, 2.0))
    assert eng._typer.out == ""
    warnings = events.warnings()
    assert len(warnings) == 1 and "3 phrases in a row" in warnings[0]
