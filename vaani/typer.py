"""Type text into whichever application has keyboard focus.

Backends, picked automatically for the session (or chosen in Settings):

* ``portal``    – xdg-desktop-portal RemoteDesktop (GNOME/KDE on Wayland). No root
                   needed; the desktop asks once for permission and remembers it.
* ``ydotool``   – uinput virtual keyboard (any desktop; needs the ydotoold service).
* ``wtype``     – Wayland virtual-keyboard protocol (wlroots compositors, KDE).
* ``xdotool``   – X11 sessions.
* ``clipboard`` – copies the text and shows a notification; the user pastes.

Keyboard-event backends can only type characters on the active keyboard layout,
so text containing other characters (Hindi, emoji, accents) is pasted through
the clipboard instead; the previous clipboard text is restored afterwards.
"""

from __future__ import annotations

import functools
import logging
import os
import secrets
import shutil
import subprocess
import threading
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Callable, Optional

from . import paths

log = logging.getLogger(__name__)

ClipboardFn = Callable[[str], bool]  # set clipboard text; True on success
ClipboardGetFn = Callable[[], Optional[str]]


def session_type() -> str:
    """"wayland" or "x11", or what the session calls itself if there is no display at all.

    A desktop started with `startx` calls itself "tty", so then the display decides."""
    name = (os.environ.get("XDG_SESSION_TYPE") or "").lower()
    if name in ("wayland", "x11"):
        return name
    if os.environ.get("WAYLAND_DISPLAY"):
        return "wayland"
    return "x11" if os.environ.get("DISPLAY") else name or "x11"


def desktop() -> str:
    return (os.environ.get("XDG_CURRENT_DESKTOP") or "").lower()


def _is_typeable_ascii(text: str) -> bool:
    return all(c in "\n\t" or 0x20 <= ord(c) < 0x7F for c in text)


# --------------------------------------------------------------------------
# Clipboard helpers (used for Unicode text and the clipboard backend)
# --------------------------------------------------------------------------

class Clipboard:
    """Sets/gets clipboard text with whatever tool the session supports.

    The Qt UI registers ``qt_setter``/``qt_getter`` so the clipboard also works
    without wl-clipboard/xclip installed (reliable when Qt runs on XWayland).
    """

    qt_setter: Optional[ClipboardFn] = None
    qt_getter: Optional[ClipboardGetFn] = None

    @classmethod
    def available(cls) -> bool:
        return bool(cls._set_cmd() or cls.qt_setter)

    @staticmethod
    def _set_cmd() -> Optional[list[str]]:
        if session_type() == "wayland" and shutil.which("wl-copy"):
            return ["wl-copy", "--type", "text/plain;charset=utf-8"]
        if os.environ.get("DISPLAY"):
            if shutil.which("xclip"):
                return ["xclip", "-selection", "clipboard", "-in"]
            if shutil.which("xsel"):
                return ["xsel", "--clipboard", "--input"]
        return None

    @staticmethod
    def _get_cmd() -> Optional[list[str]]:
        if session_type() == "wayland" and shutil.which("wl-paste"):
            return ["wl-paste", "--no-newline", "--type", "text/plain"]
        if os.environ.get("DISPLAY"):
            if shutil.which("xclip"):
                return ["xclip", "-selection", "clipboard", "-out"]
            if shutil.which("xsel"):
                return ["xsel", "--clipboard", "--output"]
        return None

    @classmethod
    def set(cls, text: str) -> bool:
        cmd = cls._set_cmd()
        if cmd:
            try:
                subprocess.run(cmd, input=text.encode("utf-8"), timeout=3, check=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True
            except (OSError, subprocess.SubprocessError):
                log.debug("clipboard command failed", exc_info=True)
        if cls.qt_setter:
            return cls.qt_setter(text)
        return False

    @classmethod
    def get(cls) -> Optional[str]:
        cmd = cls._get_cmd()
        if cmd:
            try:
                r = subprocess.run(cmd, capture_output=True, timeout=2, check=False)
                if r.returncode == 0:
                    return r.stdout.decode("utf-8", errors="replace")
            except (OSError, subprocess.SubprocessError):
                log.debug("clipboard command failed", exc_info=True)
        if cls.qt_getter:
            return cls.qt_getter()
        return None


# --------------------------------------------------------------------------
# Backends
# --------------------------------------------------------------------------

class Typer(ABC):
    name = "base"

    def __init__(self, key_delay_ms: int = 4, paste_shortcut: str = "ctrl+v") -> None:
        self.key_delay_ms = key_delay_ms
        self.paste_shortcut = paste_shortcut

    @staticmethod
    def available() -> bool:
        """True if this backend can type in this session."""
        return True

    def prepare(self) -> None:
        """Called before the first use (may ask the user for permission)."""

    @abstractmethod
    def type_text(self, text: str) -> None: ...

    @abstractmethod
    def press(self, key: str, count: int = 1) -> None:
        """key: Return | Tab | BackSpace"""

    def backspace(self, count: int) -> None:
        if count > 0:
            self.press("BackSpace", count)

    def close(self) -> None:
        pass

    # Shared: paste text via clipboard + shortcut, restoring the old clipboard.
    def _paste(self, text: str) -> bool:
        previous = Clipboard.get()
        if not Clipboard.set(text):
            return False
        time.sleep(0.05)
        self._send_paste_shortcut()
        if previous is not None and previous != text:
            def restore() -> None:
                time.sleep(0.6)  # give the target app time to read the clipboard
                Clipboard.set(previous)
            threading.Thread(target=restore, daemon=True).start()
        return True

    def _send_paste_shortcut(self) -> None:
        raise NotImplementedError


class XdotoolTyper(Typer):
    name = "xdotool"

    @staticmethod
    def available() -> bool:
        return bool(shutil.which("xdotool") and os.environ.get("DISPLAY"))

    def type_text(self, text: str) -> None:
        # xdotool remaps keycodes on the fly, so Unicode works on X11.
        subprocess.run(["xdotool", "type", "--clearmodifiers", "--delay", str(self.key_delay_ms), "--", text],
                       check=True, timeout=60)

    def press(self, key: str, count: int = 1) -> None:
        subprocess.run(["xdotool", "key", "--clearmodifiers", "--repeat", str(count), "--delay",
                        str(max(self.key_delay_ms, 8)), key], check=True, timeout=30)


class WtypeTyper(Typer):
    name = "wtype"

    @staticmethod
    def available() -> bool:
        return bool(shutil.which("wtype") and os.environ.get("WAYLAND_DISPLAY")) and "gnome" not in desktop()

    def type_text(self, text: str) -> None:
        subprocess.run(["wtype", "-d", str(self.key_delay_ms), "--", text], check=True, timeout=60)

    def press(self, key: str, count: int = 1) -> None:
        args = ["wtype"]
        for _ in range(count):
            args += ["-k", key]
        subprocess.run(args, check=True, timeout=30)


class YdotoolTyper(Typer):
    name = "ydotool"
    _KEYCODES = {"Return": 28, "Tab": 15, "BackSpace": 14, "ctrl": 29, "shift": 42, "v": 47, "Insert": 110}

    @staticmethod
    def available() -> bool:
        if not shutil.which("ydotool"):
            return False
        sock = os.environ.get("YDOTOOL_SOCKET") or f"/run/user/{os.getuid()}/.ydotool_socket"
        return os.path.exists(sock) or os.path.exists("/tmp/.ydotool_socket")

    def type_text(self, text: str) -> None:
        if not _is_typeable_ascii(text) and self._paste(text):
            return
        subprocess.run(["ydotool", "type", "-d", str(self.key_delay_ms), "--", text], check=True, timeout=60)

    def press(self, key: str, count: int = 1) -> None:
        code = self._KEYCODES[key]
        seq = []
        for _ in range(count):
            seq += [f"{code}:1", f"{code}:0"]
        subprocess.run(["ydotool", "key", *seq], check=True, timeout=30)

    def _send_paste_shortcut(self) -> None:
        k = self._KEYCODES
        combo = {
            "ctrl+v": [k["ctrl"], k["v"]],
            "ctrl+shift+v": [k["ctrl"], k["shift"], k["v"]],
            "shift+insert": [k["shift"], k["Insert"]],
        }.get(self.paste_shortcut, [k["ctrl"], k["v"]])
        seq = [f"{c}:1" for c in combo] + [f"{c}:0" for c in reversed(combo)]
        subprocess.run(["ydotool", "key", *seq], check=True, timeout=10)


class PortalTyper(Typer):
    """Keyboard input through org.freedesktop.portal.RemoteDesktop (jeepney D-Bus)."""

    name = "portal"
    _KEYSYMS = {"Return": 0xFF0D, "Tab": 0xFF09, "BackSpace": 0xFF08, "ctrl": 0xFFE3, "shift": 0xFFE1,
                "Insert": 0xFF63, "v": 0x76}
    _DEVICE_KEYBOARD = 1
    _PERSIST_UNTIL_REVOKED = 2

    def __init__(self, key_delay_ms: int = 4, paste_shortcut: str = "ctrl+v") -> None:
        super().__init__(key_delay_ms, paste_shortcut)
        self._conn: Any = None  # jeepney.io.blocking.DBusConnection
        self._session: Optional[str] = None
        self._lock = threading.Lock()

    @staticmethod
    def available() -> bool:
        # Works on Wayland and on X11 sessions whose portal backend implements
        # RemoteDesktop (GNOME, KDE); asking the portal is the only reliable test.
        return portal_version() >= 1

    @staticmethod
    def _token_file() -> Path:
        return paths.data_dir() / "portal_restore_token"

    def prepare(self) -> None:
        with self._lock:
            if self._session is None:
                self._open_session()

    def close(self) -> None:
        with self._lock:
            self._disconnect()

    # -- D-Bus plumbing ---------------------------------------------------
    def _disconnect(self) -> None:
        conn, self._conn, self._session = self._conn, None, None
        if conn is not None:
            try:
                conn.close()
            except Exception:  # the other side may be gone already
                log.debug("Could not close the portal connection", exc_info=True)

    def _portal_call(self, method: str, signature: str, body: tuple, timeout: float = 10) -> Any:
        from jeepney import DBusAddress, new_method_call

        addr = DBusAddress("/org/freedesktop/portal/desktop", bus_name="org.freedesktop.portal.Desktop",
                           interface="org.freedesktop.portal.RemoteDesktop")
        reply = self._conn.send_and_get_reply(new_method_call(addr, method, signature, body), timeout=timeout)
        if reply.header.message_type.name == "error":
            raise RuntimeError(f"Portal {method} failed: {reply.body}")
        return reply

    def _request(self, method: str, signature: str, make_body: Callable[[str], tuple], timeout: float = 30) -> dict:
        """Call a portal method that answers through a Request.Response signal."""
        from jeepney import MatchRule, message_bus
        from jeepney.io.blocking import Proxy

        token = "vaani_" + secrets.token_hex(6)
        sender = self._conn.unique_name.lstrip(":").replace(".", "_")
        request_path = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"
        rule = MatchRule(type="signal", interface="org.freedesktop.portal.Request", member="Response",
                         path=request_path)
        Proxy(message_bus, self._conn).AddMatch(rule)
        with self._conn.filter(rule) as queue:
            self._portal_call(method, signature, make_body(token))
            signal = self._conn.recv_until_filtered(queue, timeout=timeout)
        code, results = signal.body
        if code == 1:
            raise PermissionError("Keyboard access was denied in the desktop's permission dialog")
        if code != 0:
            raise RuntimeError(f"Portal {method} was cancelled (code {code})")
        return {k: v[1] for k, v in results.items()}

    def _open_session(self) -> None:
        from jeepney.io.blocking import open_dbus_connection

        self._conn = open_dbus_connection(bus="SESSION")
        try:
            self._session = self._ask_for_keyboard()
        except BaseException:
            self._disconnect()
            raise

    def _ask_for_keyboard(self) -> str:
        """Start a portal session that may type, and return its name."""
        res = self._request("CreateSession", "a{sv}", lambda tok: (
            {"handle_token": ("s", tok), "session_handle_token": ("s", tok + "_s")},))
        session: str = res["session_handle"]

        options: dict[str, tuple[str, Any]] = {"types": ("u", self._DEVICE_KEYBOARD)}
        token_file = self._token_file()
        if portal_version() >= 2:  # remembering the permission needs RemoteDesktop v2 (portal 1.17+)
            options["persist_mode"] = ("u", self._PERSIST_UNTIL_REVOKED)
            if token_file.exists():
                options["restore_token"] = ("s", token_file.read_text().strip())
        else:
            log.info("RemoteDesktop portal v%d cannot remember permission; the dialog appears "
                     "once each time Vaani starts", portal_version())
        self._request("SelectDevices", "oa{sv}", lambda tok: (session, {**options, "handle_token": ("s", tok)}))
        # Start shows the permission dialog the first time; give the user time to answer.
        started = self._request("Start", "osa{sv}", lambda tok: (session, "", {"handle_token": ("s", tok)}),
                                timeout=180)
        if started.get("restore_token"):
            paths.write_file(token_file, started["restore_token"], private=True)
        return session

    def _keysym(self, keysym: int, pressed: bool) -> None:
        self._portal_call("NotifyKeyboardKeysym", "oa{sv}iu", (self._session, {}, keysym, 1 if pressed else 0))

    def _tap(self, keysym: int) -> None:
        self._keysym(keysym, True)
        self._keysym(keysym, False)
        if self.key_delay_ms:
            time.sleep(self.key_delay_ms / 1000.0)

    def _with_session(self, fn: Callable[[], None]) -> None:
        with self._lock:
            for attempt in (1, 2):
                if self._session is None:
                    self._open_session()
                try:
                    fn()
                    return
                except (RuntimeError, OSError):
                    if attempt == 2:
                        raise
                    log.info("Portal session lost; reconnecting")
                    self._disconnect()

    # -- Typer API --------------------------------------------------------
    def type_text(self, text: str) -> None:
        if not _is_typeable_ascii(text):
            if self._paste(text):
                return
            log.warning("Text has characters the keyboard layout may not have; install wl-clipboard "
                        "for reliable Unicode typing")

        def run() -> None:
            for ch in text:
                if ch == "\n":
                    self._tap(self._KEYSYMS["Return"])
                elif ch == "\t":
                    self._tap(self._KEYSYMS["Tab"])
                elif ord(ch) < 0x100:
                    self._tap(ord(ch))  # Latin-1 keysyms equal their code points
                else:
                    self._tap(0x01000000 + ord(ch))  # Unicode keysym (works if the layout has it)

        self._with_session(run)

    def press(self, key: str, count: int = 1) -> None:
        sym = self._KEYSYMS[key]

        def run() -> None:
            for _ in range(count):
                self._tap(sym)

        self._with_session(run)

    def _send_paste_shortcut(self) -> None:
        k = self._KEYSYMS
        combo = {
            "ctrl+v": [k["ctrl"], k["v"]],
            "ctrl+shift+v": [k["ctrl"], k["shift"], k["v"]],
            "shift+insert": [k["shift"], k["Insert"]],
        }.get(self.paste_shortcut, [k["ctrl"], k["v"]])

        def run() -> None:
            for c in combo:
                self._keysym(c, True)
            for c in reversed(combo):
                self._keysym(c, False)

        self._with_session(run)


class ClipboardTyper(Typer):
    """Fallback: copy the text and tell the user to paste it."""

    name = "clipboard"
    notify: Optional[Callable[[str], None]] = None

    def __init__(self, key_delay_ms: int = 4, paste_shortcut: str = "ctrl+v") -> None:
        super().__init__(key_delay_ms, paste_shortcut)
        self._buffer = ""

    @staticmethod
    def available() -> bool:
        return Clipboard.available()

    def type_text(self, text: str) -> None:
        self._buffer = (self._buffer + text)[-5000:]
        if Clipboard.set(self._buffer) and self.notify:
            self.notify("Copied to clipboard — press Ctrl+V to paste")

    def press(self, key: str, count: int = 1) -> None:
        if key == "Return":
            self.type_text("\n" * count)
        elif key == "BackSpace":
            self._buffer = self._buffer[:-count] if count else self._buffer
            Clipboard.set(self._buffer)


@functools.lru_cache(maxsize=1)
def portal_version() -> int:
    """Version of org.freedesktop.portal.RemoteDesktop, 0 if there is none."""
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return 0
    try:
        from jeepney import DBusAddress, Properties
        from jeepney.io.blocking import open_dbus_connection
    except ImportError:
        return 0
    try:
        with open_dbus_connection(bus="SESSION") as conn:
            addr = DBusAddress("/org/freedesktop/portal/desktop", bus_name="org.freedesktop.portal.Desktop",
                               interface="org.freedesktop.portal.RemoteDesktop")
            reply = conn.send_and_get_reply(Properties(addr).get("version"), timeout=5)
        if reply.header.message_type.name == "error":
            return 0
        return int(reply.body[0][1])
    except Exception:
        log.debug("RemoteDesktop portal not available", exc_info=True)
        return 0


_BACKENDS: dict[str, type[Typer]] = {
    "portal": PortalTyper, "ydotool": YdotoolTyper, "wtype": WtypeTyper, "xdotool": XdotoolTyper,
}


def auto_backend() -> str:
    if session_type() == "x11":
        order = ["xdotool", "ydotool", "portal"]
    else:
        order = ["ydotool", "wtype", "portal", "xdotool"]
    for name in order:
        if _BACKENDS[name].available():
            return name
    return "clipboard"


def create_typer(method: str, key_delay_ms: int = 4, paste_shortcut: str = "ctrl+v") -> Typer:
    name = auto_backend() if method == "auto" else method
    cls: type[Typer] = _BACKENDS.get(name, ClipboardTyper)
    if cls is not ClipboardTyper and not cls.available():
        log.warning("Typing backend %s is not available here; falling back to clipboard", name)
        cls = ClipboardTyper
    return cls(key_delay_ms, paste_shortcut)


def backend_report() -> dict[str, bool]:
    report = {name: cls.available() for name, cls in _BACKENDS.items()}
    report["clipboard"] = ClipboardTyper.available()
    return report
