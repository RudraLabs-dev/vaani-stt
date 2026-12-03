"""Platform detection: sound server, capture backend, typing order, desktop shortcuts.

No hardware or desktop needed: system tools are faked.
"""

import subprocess

import pytest

from vaani import audio, desktop, typer

PACTL_SOURCES = """Source #52
	State: SUSPENDED
	Name: alsa_output.pci-0000_00_1f.3.analog-stereo.monitor
	Description: Monitor of Built-in Audio Analog Stereo
	Monitor of Sink: alsa_output.pci-0000_00_1f.3.analog-stereo
Source #53
	State: RUNNING
	Name: alsa_input.usb-Plantronics_BT100-00.mono-fallback
	Description: Dell BT100 Mono
	Monitor of Sink: n/a
Source #54
	Name: alsa_input.pci-0000_00_1f.3.analog-stereo
	Description: Built-in Audio Analog Stereo
	Monitor of Sink: n/a
"""


def test_pactl_sources_skip_speaker_monitors():
    assert audio.parse_pactl_sources(PACTL_SOURCES) == [
        ("alsa_input.usb-Plantronics_BT100-00.mono-fallback", "Dell BT100 Mono"),
        ("alsa_input.pci-0000_00_1f.3.analog-stereo", "Built-in Audio Analog Stereo"),
    ]


@pytest.mark.parametrize("server_line, expected", [
    ("Server Name: PulseAudio (on PipeWire 1.0.5)", "pipewire"),  # Ubuntu 22.10+
    ("Server Name: pulseaudio", "pulseaudio"),  # Ubuntu 22.04
])
def test_sound_server_detection(monkeypatch, server_line, expected):
    audio.sound_server.cache_clear()
    monkeypatch.setattr(audio.shutil, "which", lambda name: f"/usr/bin/{name}")

    def fake_run(cmd, **kw):
        assert kw["env"]["LC_ALL"] == "C"  # labels must not be translated
        return subprocess.CompletedProcess(cmd, 0, f"Server String: /run/user/1000/pulse/native\n{server_line}\n", "")

    monkeypatch.setattr(audio.subprocess, "run", fake_run)
    try:
        assert audio.sound_server() == expected
    finally:
        audio.sound_server.cache_clear()


def _fake_system(monkeypatch, server, have):
    monkeypatch.setattr(audio, "sound_server", lambda: server)
    for name, cls in audio._CAPTURES.items():
        monkeypatch.setattr(cls, "available", classmethod(lambda c, n=name: n in have))


def test_pulseaudio_system_records_with_parec(monkeypatch):
    # Ubuntu 22.04: pw-record is installed, but PipeWire does not handle audio there
    _fake_system(monkeypatch, "pulseaudio", {"pipewire", "pulse", "sounddevice"})
    assert audio.resolve_backend("auto") == "pulse"
    cap = audio.create_capture("auto", lambda c: None, "alsa_input.x")
    assert isinstance(cap, audio.PulseCapture)
    assert "--device=alsa_input.x" in cap._command() and "--raw" in cap._command()


def test_pipewire_system_records_with_pw_record(monkeypatch):
    _fake_system(monkeypatch, "pipewire", {"pipewire", "pulse"})
    assert audio.resolve_backend("auto") == "pipewire"
    _fake_system(monkeypatch, "pipewire", {"pulse"})
    assert audio.resolve_backend("auto") == "pulse"


def test_missing_recorder_has_install_hint(monkeypatch):
    _fake_system(monkeypatch, "pulseaudio", set())
    with pytest.raises(RuntimeError, match="pulseaudio-utils"):
        audio.resolve_backend("auto")
    with pytest.raises(RuntimeError, match="pulseaudio-utils"):
        audio.create_capture("pulse", lambda c: None)


def test_x11_typing_falls_back_to_portal(monkeypatch):
    monkeypatch.setattr(typer, "session_type", lambda: "x11")
    for name, cls in typer._BACKENDS.items():
        monkeypatch.setattr(cls, "available", staticmethod(lambda n=name: n == "portal"))
    assert typer.auto_backend() == "portal"
    monkeypatch.setattr(typer.XdotoolTyper, "available", staticmethod(lambda: True))
    assert typer.auto_backend() == "xdotool"


def test_portal_needs_dbus(monkeypatch):
    typer.portal_version.cache_clear()
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    try:
        assert typer.portal_version() == 0 and not typer.PortalTyper.available()
    finally:
        typer.portal_version.cache_clear()


@pytest.mark.parametrize("name, gnome", [
    ("ubuntu:GNOME", True), ("Budgie:GNOME", True), ("KDE", False), ("XFCE", False),
    ("X-Cinnamon", False), ("MATE", False),
])
def test_shortcut_only_written_where_gnome_reads_it(monkeypatch, name, gnome):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", name)
    monkeypatch.setattr(desktop.shutil, "which", lambda n: "/usr/bin/gsettings")
    monkeypatch.setattr(desktop, "_gsettings", lambda *a: "@as []")
    assert desktop.gnome_available() is gnome
    if not gnome:
        steps = desktop.shortcut_help("<Control><Super>h")
        assert "toggle" in steps and "Ctrl+Super+H" in steps


def test_human_binding():
    assert desktop.human_binding("<Control><Super>h") == "Ctrl+Super+H"
    assert desktop.human_binding("<Primary><Shift>F9") == "Ctrl+Shift+F9"
