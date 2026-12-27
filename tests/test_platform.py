"""Platform detection: sound server, capture backend, typing order, desktop shortcuts.

No hardware or desktop needed: system tools are faked.
"""

import subprocess
import sys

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


class FakePortal:
    """A D-Bus connection on which every portal request fails."""

    unique_name = ":1.23"

    def __init__(self):
        self.closed = False

    def send_and_get_reply(self, *_args, **_kwargs):
        raise ConnectionResetError("the portal went away")

    def close(self):
        self.closed = True


def test_failed_portal_session_closes_its_connection(monkeypatch):
    blocking = pytest.importorskip("jeepney.io.blocking")
    opened = []
    monkeypatch.setattr(blocking, "open_dbus_connection", lambda bus: opened.append(FakePortal()) or opened[-1])
    portal = typer.PortalTyper()
    for _ in range(2):
        with pytest.raises(ConnectionResetError):
            portal.prepare()
    assert [conn.closed for conn in opened] == [True, True]


@pytest.mark.parametrize("env, expected", [
    ({"XDG_SESSION_TYPE": "wayland", "DISPLAY": ":0"}, "wayland"),
    ({"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"}, "x11"),
    ({"XDG_SESSION_TYPE": "tty", "DISPLAY": ":0"}, "x11"),  # started with `startx`
    ({"XDG_SESSION_TYPE": "tty", "WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}, "wayland"),
    ({"DISPLAY": ":0"}, "x11"),
    ({"XDG_SESSION_TYPE": "tty"}, "tty"),  # SSH or a text console: no display at all
])
def test_session_type(monkeypatch, env, expected):
    for name in ("XDG_SESSION_TYPE", "WAYLAND_DISPLAY", "DISPLAY"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert typer.session_type() == expected


# --------------------------------------------------------------------------
# Keyboard shortcut
# --------------------------------------------------------------------------

GNOME = "org.gnome.settings-daemon.plugins.media-keys"
BUDGIE = "org.buddiesofbudgie.settings-daemon.plugins.media-keys"


@pytest.fixture
def settings(monkeypatch):
    """Fake gsettings: {schema: {key: value}}. A schema that is not in it is not installed."""
    store = {GNOME: {"custom-keybindings": "@as []"}}

    def gsettings(action, schema, key="", *value):
        if schema not in store and ":" not in schema:
            raise subprocess.CalledProcessError(1, "gsettings", stderr=f"No such schema “{schema}”")
        entry = store.setdefault(schema, {})
        if action == "set":
            entry[key] = value[0] if value[0].startswith("[") else repr(value[0])
        elif action == "reset-recursively":
            del store[schema]
        elif action == "list-recursively":
            return "\n".join(f"{schema} {k} {v}" for k, v in entry.items())
        return entry.get(key, "''")

    monkeypatch.setattr(desktop, "gsettings", gsettings)
    monkeypatch.setattr(desktop, "vaani_command", lambda: "/home/u/.local/bin/vaani")
    return store


@pytest.mark.parametrize("name, automatic", [
    ("ubuntu:GNOME", True), ("Budgie:GNOME", True), ("Budgie", True), ("", True),
    ("KDE", False), ("XFCE", False), ("X-Cinnamon", False), ("MATE", False),
])
def test_shortcut_is_only_set_where_the_desktop_reads_it(monkeypatch, settings, name, automatic):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", name)
    assert desktop.can_set_shortcut() is automatic
    if not automatic:
        assert desktop.registered_shortcut() == ""
        steps = desktop.shortcut_help("<Control><Super>h")
        assert "toggle" in steps and "Ctrl+Super+H" in steps


def test_shortcut_needs_gsettings(monkeypatch):
    def missing(*_args):
        raise FileNotFoundError("gsettings")

    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:GNOME")
    monkeypatch.setattr(desktop, "gsettings", missing)
    assert not desktop.can_set_shortcut() and desktop.registered_shortcut() == ""


@pytest.mark.parametrize("name, new_budgie, schema", [
    ("ubuntu:GNOME", False, GNOME), ("Budgie:GNOME", False, GNOME),
    ("Budgie", True, BUDGIE),  # Budgie 10.10 does not read GNOME's settings any more
    ("ubuntu:GNOME", True, GNOME),  # Budgie is installed next to GNOME, but not running
])
def test_shortcut_is_set_and_removed(monkeypatch, settings, name, new_budgie, schema):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", name)
    if new_budgie:
        settings[BUDGIE] = {}
    settings[schema]["custom-keybindings"] = "['/other/']"
    before = {key: dict(value) for key, value in settings.items()}

    desktop.register_shortcut("<Control><Super>h")
    desktop.register_shortcut("<Control><Super>v")  # another key: still one entry
    other, ours = desktop.parse_list(settings[schema]["custom-keybindings"])
    assert other == "/other/" and ours.startswith("/" + schema.replace(".", "/") + "/custom-keybindings/")
    assert settings[f"{schema}.custom-keybinding:{ours}"] == {
        "name": "'Vaani voice typing'", "command": "'/home/u/.local/bin/vaani toggle'",
        "binding": "'<Control><Super>v'"}
    assert desktop.registered_shortcut() == "<Control><Super>v"

    desktop.unregister_shortcut()
    assert desktop.registered_shortcut() == "" and settings == before


def test_budgie_can_forget_the_shortcut(monkeypatch, settings):
    # Budgie cleans its list up by looking for "custom" in the name of an entry
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Budgie")
    settings[BUDGIE] = {"custom-keybindings": "@as []"}
    desktop.register_shortcut("<Control><Super>h")
    path = desktop.parse_list(settings[BUDGIE]["custom-keybindings"])[0]
    assert "custom" in path.split("/")[-2]


def test_shortcut_conflicts(monkeypatch, settings):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:GNOME")
    settings["org.gnome.desktop.wm.keybindings"] = {
        "minimize": "['<Super>h']", "close": "['<Alt>F4', '<Primary><Super>H']", "begin-move": "@as []"}
    settings[GNOME]["custom-keybindings"] = "['/mine/']"
    settings[f"{GNOME}.custom-keybinding:/mine/"] = {"name": "'My notes'", "binding": "'<Super><Shift>n'"}
    # the same keys in another spelling and order, but not <Super>h without Control
    assert desktop.shortcut_conflicts("<Super><Control>h") == ["close (keybindings)"]
    assert desktop.shortcut_conflicts("<Shift><Super>N") == ["My notes"]
    desktop.register_shortcut("<Control><Super>j")
    assert desktop.shortcut_conflicts("<Control><Super>j") == []  # our own entry is no conflict


@pytest.mark.parametrize("value", ["", "nothing here", "'text'", "[1, 2"])
def test_an_unreadable_list_is_never_taken_for_an_empty_one(value):
    with pytest.raises(ValueError):
        desktop.parse_list(value)


def test_human_binding():
    assert desktop.human_binding("<Control><Super>h") == "Ctrl+Super+H"
    assert desktop.human_binding("<Primary><Shift>F9") == "Ctrl+Shift+F9"


@pytest.mark.parametrize("busy", [True, False])
def test_vaani_ends_at_once_while_a_model_is_still_downloading(busy):
    """Python would crash if it shut down normally while native code runs in a thread."""
    code = f"""
import atexit, threading, time
from vaani import cli
atexit.register(print, "normal shutdown")
if {busy}:
    threading.Thread(target=time.sleep, args=(60,), daemon=True).start()
print("stopped")
raise SystemExit(cli._end(3))
"""
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30, check=False)
    assert done.returncode == 3, done.stderr
    assert done.stdout.split("\n")[:-1] == (["stopped"] if busy else ["stopped", "normal shutdown"])
