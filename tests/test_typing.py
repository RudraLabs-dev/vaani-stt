"""Text on its way into other apps, above all Hindi.

The programs that type (xdotool, wtype, ydotool) and the clipboard are small fakes that write
down what they were asked to do. The portal is replaced where Vaani would send it a key.
"""

import time

import pytest

from vaani import typer

HINDI = "मैं कल बाज़ार जाऊँगा। "
CTRL, V, SHIFT, INSERT = 0xFFE3, 0x76, 0xFFE1, 0xFF63


@pytest.fixture
def desktop(monkeypatch, tmp_path):
    """A Wayland and X11 session with fake programs. ``log()`` lists their calls."""
    log, clipboard = tmp_path / "log", tmp_path / "clipboard"
    log.write_text("")
    clipboard.write_text("copied before", encoding="utf-8")
    record = f'for a in "$@"; do printf "%s\\037" "$a"; done >>"{log}"; echo >>"{log}"'
    programs = {
        "xdotool": f'printf "xdotool\\037" >>"{log}"; {record}',
        "wtype": f'printf "wtype\\037" >>"{log}"; {record}',
        # whoever pastes gets what the clipboard holds at that moment
        "ydotool": f'printf "ydotool\\037%s\\037" "$(cat "{clipboard}")" >>"{log}"; {record}',
        "wl-copy": f'cat >"{clipboard}.new"; mv "{clipboard}.new" "{clipboard}"',
        "wl-paste": f'cat "{clipboard}"',
    }
    for name, code in programs.items():
        file = tmp_path / "bin" / name
        file.parent.mkdir(exist_ok=True)
        file.write_text(f"#!/bin/sh\n{code}\n")
        file.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:/usr/bin:/bin")
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    monkeypatch.setenv("LC_ALL", "C.UTF-8")
    monkeypatch.setattr(typer.Clipboard, "qt_setter", None)
    monkeypatch.setattr(typer.Clipboard, "qt_getter", None)

    class Desktop:
        programs_dir = tmp_path / "bin"

        def log(self):
            return [line.split("\037")[:-1] for line in log.read_text(encoding="utf-8").splitlines()]

        def clipboard(self):
            return clipboard.read_text(encoding="utf-8")

        def wait_for_clipboard(self, text):
            deadline = time.monotonic() + 5
            while self.clipboard() != text and time.monotonic() < deadline:
                time.sleep(0.02)
            return self.clipboard()

    return Desktop()


@pytest.fixture
def portal(desktop, monkeypatch):
    """A portal typer with permission. ``keys``: (key, pressed, what the clipboard holds then)."""
    portal = typer.PortalTyper(key_delay_ms=0)
    portal._session = "/session"
    portal.keys = []
    monkeypatch.setattr(portal, "_keysym",
                        lambda key, pressed: portal.keys.append((key, pressed, desktop.clipboard())))
    return portal


@pytest.mark.parametrize("cls", [typer.XdotoolTyper, typer.WtypeTyper])
def test_hindi_is_typed_in_one_piece(desktop, cls):
    cls(key_delay_ms=4).type_text(HINDI)
    [call] = desktop.log()
    assert call[0] == cls.name and call[-2:] == ["--", HINDI]
    assert desktop.clipboard() == "copied before"


def test_ydotool_pastes_hindi_and_gives_the_clipboard_back(desktop):
    typer.YdotoolTyper().type_text(HINDI)
    assert desktop.log() == [["ydotool", HINDI, "key", "29:1", "47:1", "47:0", "29:0"]]  # Ctrl+V
    assert desktop.wait_for_clipboard("copied before") == "copied before"


def test_ydotool_types_english_without_the_clipboard(desktop):
    typer.YdotoolTyper().type_text("Hello, world.")
    [call] = desktop.log()
    assert call[2:] == ["type", "-d", "4", "--", "Hello, world."]


@pytest.mark.parametrize("shortcut, keys", [
    ("ctrl+v", [CTRL, V]), ("ctrl+shift+v", [CTRL, SHIFT, V]), ("shift+insert", [SHIFT, INSERT])])
def test_portal_pastes_hindi_and_gives_the_clipboard_back(desktop, portal, shortcut, keys):
    portal.paste_shortcut = shortcut
    portal.type_text(HINDI)
    assert portal.keys == [(k, True, HINDI) for k in keys] + [(k, False, HINDI) for k in reversed(keys)]
    assert desktop.wait_for_clipboard("copied before") == "copied before"


def test_portal_types_hindi_letter_by_letter_without_a_clipboard(desktop, portal):
    for name in ("wl-copy", "wl-paste"):
        (desktop.programs_dir / name).write_text("#!/bin/sh\nexit 1\n")
    portal.type_text("मैं")
    assert [key for key, pressed, _ in portal.keys if pressed] == [0x01000000 + ord(c) for c in "मैं"]


@pytest.mark.parametrize("cls, expected", [
    (typer.XdotoolTyper, ["--repeat", "22"]), (typer.WtypeTyper, ["-k", "BackSpace"] * 22),
    (typer.YdotoolTyper, ["14:1", "14:0"] * 22)])
def test_delete_that_removes_every_letter(desktop, cls, expected):
    assert len(HINDI) == 22
    cls().backspace(len(HINDI))
    call = " ".join(desktop.log()[0])
    assert " ".join(expected) in call
    assert call.count("BackSpace") == (22 if cls is typer.WtypeTyper else cls is typer.XdotoolTyper)


def test_portal_deletes_every_letter(portal):
    portal.backspace(len(HINDI))
    assert [key for key, pressed, _ in portal.keys if pressed] == [0xFF08] * len(HINDI)


def test_clipboard_backend_collects_hindi_and_says_what_to_do(desktop, monkeypatch):
    told = []
    monkeypatch.setattr(typer.ClipboardTyper, "notify", staticmethod(told.append))
    backend = typer.ClipboardTyper()
    backend.type_text(HINDI)
    backend.type_text("ठीक है।")
    assert desktop.clipboard() == HINDI + "ठीक है।"
    assert len(told) == 2 and "Ctrl+V" in told[0]
    backend.backspace(len("ठीक है।"))
    assert desktop.clipboard() == HINDI


@pytest.mark.parametrize("cls, enter, tab", [
    (typer.XdotoolTyper, "Return", "Tab"), (typer.WtypeTyper, "-k Return", "-k Tab"),
    (typer.YdotoolTyper, "28:1 28:0", "15:1 15:0")])
def test_new_line_and_tab(desktop, cls, enter, tab):
    cls().press("Return")
    cls().press("Tab")
    first, second = (" ".join(call) for call in desktop.log())
    assert first.endswith(enter) and second.endswith(tab)
