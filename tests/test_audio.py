"""Capture-format handling that differs between PipeWire versions (no hardware needed)."""

import io
import sys

import numpy as np

from vaani import audio


def _cap():
    return audio.PipeWireCapture(lambda chunk: None)


def _pcm(values, dtype):
    return np.array(values, dtype=dtype).tobytes()


def test_portaudio_without_a_sound_server_is_not_available(monkeypatch, tmp_path):
    (tmp_path / "sounddevice.py").write_text("raise RuntimeError('Error initializing PortAudio')")
    monkeypatch.syspath_prepend(tmp_path)
    monkeypatch.delitem(sys.modules, "sounddevice", raising=False)
    assert not audio.SoundDeviceCapture.available()


def test_raw_stream_passes_through():
    data = _pcm([1, -2, 3], "<i2")
    rest, dtype = _cap()._skip_header(io.BytesIO(b""), data)
    assert rest == data and dtype == "<i2"


def test_sun_au_header_is_skipped():
    # pw-record < 1.2 style container: ".snd", data offset, size, encoding (3 = s16 BE), rate, channels
    header = b".snd" + (32).to_bytes(4, "big") + (0xFFFFFFFF).to_bytes(4, "big") \
        + (3).to_bytes(4, "big") + (16000).to_bytes(4, "big") + (1).to_bytes(4, "big") + b"\0" * 8
    audio_bytes = _pcm([100, -200, 300, -400], ">i2")
    stream = io.BytesIO(header + audio_bytes)
    first = stream.read(64)
    rest, dtype = _cap()._skip_header(stream, first)
    assert dtype == ">i2"
    samples = np.frombuffer(rest + stream.read(), dtype=dtype)
    assert samples.tolist() == [100, -200, 300, -400]


def test_wav_header_is_skipped():
    body = _pcm([5, 6, 7], "<i2")
    wav = io.BytesIO()
    import wave

    with wave.open(wav, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(body)
    stream = io.BytesIO(wav.getvalue())
    first = stream.read(16)
    rest, dtype = _cap()._skip_header(stream, first)
    assert np.frombuffer(rest + stream.read(), dtype=dtype).tolist() == [5, 6, 7]


def test_capture_exit_is_reported(monkeypatch):
    """A recorder that dies at once (e.g. unsupported option) must call on_error."""
    errors = []
    cap = audio.PipeWireCapture(lambda chunk: None, on_error=errors.append)
    monkeypatch.setattr(audio, "_pw_record_has_raw", lambda: False)
    import subprocess

    real_popen = subprocess.Popen
    monkeypatch.setattr(audio.subprocess, "Popen", lambda cmd, **kw: real_popen(
        ["sh", "-c", "echo \"pw-record: unrecognized option '--raw'\" >&2; exit 1"], **kw))
    cap.start()
    cap._thread.join(5)
    assert errors == ["pw-record: unrecognized option '--raw'"]
    cap.stop()


def test_little_endian_au_header_is_skipped():
    # what pw-record 1.6 writes to stdout without --raw: "dns." + little-endian fields and samples
    header = b"dns." + (24).to_bytes(4, "little") + (8).to_bytes(4, "little") \
        + (3).to_bytes(4, "little") + (16000).to_bytes(4, "little") + (1).to_bytes(4, "little")
    stream = io.BytesIO(header + _pcm([7, -8, 9, -10], "<i2") + b"\0" * 64)
    first = stream.read(64)
    rest, dtype = _cap()._skip_header(stream, first)
    assert np.frombuffer(rest, dtype=dtype)[:4].tolist() == [7, -8, 9, -10]
