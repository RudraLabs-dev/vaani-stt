"""Desktop integration: keyboard shortcut (automatic on GNOME, instructions
elsewhere), autostart, launcher, notifications."""

from __future__ import annotations

import ast
import logging
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from . import APP_NAME, paths

log = logging.getLogger(__name__)

_MEDIA_KEYS = "org.gnome.settings-daemon.plugins.media-keys"
_CUSTOM = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"
_SHORTCUT_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/vaani/"
_ICON_SRC = Path(__file__).resolve().parent / "resources" / "vaani.svg"


def vaani_command() -> str:
    """Absolute command that starts this installation of Vaani."""
    exe = shutil.which("vaani")
    if exe:
        return shlex.quote(exe)
    return f"{shlex.quote(sys.executable)} -m vaani"


def _gsettings(*args: str) -> str:
    return subprocess.run(["gsettings", *args], capture_output=True, text=True, timeout=5, check=True).stdout.strip()


def _parse_list(value: str) -> list[str]:
    value = value.strip()
    if value.startswith("@as"):
        value = value[3:].strip()
    try:
        parsed = ast.literal_eval(value)
        return [str(v) for v in parsed]
    except (ValueError, SyntaxError):
        return []


# Desktops whose custom shortcuts are gnome-settings-daemon media-keys entries.
_GSD_DESKTOPS = ("gnome", "unity", "budgie", "pantheon")


def current_desktop() -> str:
    return (os.environ.get("XDG_CURRENT_DESKTOP") or "").lower()


def gnome_available() -> bool:
    """True if a shortcut written to GNOME's settings will actually work here.

    Other desktops (Xubuntu, Kubuntu, …) may have the GNOME schemas installed
    too, but ignore them, so the desktop name decides. With no desktop name
    (e.g. over SSH) the schema check alone decides."""
    desk = current_desktop()
    if desk and not any(d in desk for d in _GSD_DESKTOPS):
        return False
    if not shutil.which("gsettings"):
        return False
    try:
        _gsettings("get", _MEDIA_KEYS, "custom-keybindings")
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def shortcut_conflicts(binding: str) -> list[str]:
    """Names of existing GNOME shortcuts that already use ``binding``."""
    norm = binding.lower().replace("<ctrl>", "<control>").replace("<primary>", "<control>")
    hits = []
    for schema in ("org.gnome.desktop.wm.keybindings", "org.gnome.shell.keybindings",
                   "org.gnome.mutter.keybindings", "org.gnome.settings-daemon.plugins.media-keys"):
        try:
            out = _gsettings("list-recursively", schema)
        except (OSError, subprocess.SubprocessError):
            continue
        for line in out.splitlines():
            parts = line.split(" ", 2)
            if len(parts) == 3 and norm in parts[2].lower().replace("<primary>", "<control>"):
                hits.append(f"{parts[1]} ({schema.rsplit('.', 1)[-1]})")
    return hits


def register_shortcut(binding: str) -> None:
    """Create/update a GNOME custom shortcut that runs ``vaani toggle``."""
    current = _parse_list(_gsettings("get", _MEDIA_KEYS, "custom-keybindings"))
    if _SHORTCUT_PATH not in current:
        current.append(_SHORTCUT_PATH)
        _gsettings("set", _MEDIA_KEYS, "custom-keybindings", str(current))
    schema = f"{_CUSTOM}:{_SHORTCUT_PATH}"
    _gsettings("set", schema, "name", f"{APP_NAME} voice typing")
    _gsettings("set", schema, "command", f"{vaani_command()} toggle")
    _gsettings("set", schema, "binding", binding)


def unregister_shortcut() -> None:
    current = _parse_list(_gsettings("get", _MEDIA_KEYS, "custom-keybindings"))
    if _SHORTCUT_PATH in current:
        current.remove(_SHORTCUT_PATH)
        _gsettings("set", _MEDIA_KEYS, "custom-keybindings", str(current))
    schema = f"{_CUSTOM}:{_SHORTCUT_PATH}"
    for key in ("name", "command", "binding"):
        try:
            _gsettings("reset", schema, key)
        except (OSError, subprocess.SubprocessError):
            pass


def registered_shortcut() -> str:
    try:
        current = _parse_list(_gsettings("get", _MEDIA_KEYS, "custom-keybindings"))
        if _SHORTCUT_PATH not in current:
            return ""
        return _gsettings("get", f"{_CUSTOM}:{_SHORTCUT_PATH}", "binding").strip("'")
    except (OSError, subprocess.SubprocessError):
        return ""


def human_binding(binding: str) -> str:
    """'<Control><Super>h' → 'Ctrl+Super+H'."""
    names = {"control": "Ctrl", "primary": "Ctrl", "ctrl": "Ctrl", "super": "Super", "alt": "Alt",
             "shift": "Shift", "meta": "Meta"}
    mods, key, rest = [], "", binding
    while rest.startswith("<") and ">" in rest:
        mod, rest = rest[1:].split(">", 1)
        mods.append(names.get(mod.lower(), mod))
    key = rest.upper() if len(rest) == 1 else rest
    return "+".join(mods + ([key] if key else []))


def shortcut_help(binding: str) -> str:
    """Plain-text steps to bind `vaani toggle` on desktops Vaani cannot configure itself."""
    keys = human_binding(binding) or "a key"
    command = f"{vaani_command()} toggle"
    desk = current_desktop()
    if "kde" in desk:
        steps = ("System Settings → Keyboard → Shortcuts → “Add New” → “Command or Script…” "
                 f"(Plasma 5: Shortcuts → Custom Shortcuts → Edit → New → Global Shortcut → Command/URL). "
                 f"Command: {command}   Shortcut: {keys}")
    elif "xfce" in desk:
        steps = f"Settings → Keyboard → Application Shortcuts → “+ Add”. Command: {command}, then press {keys}."
    elif "mate" in desk:
        steps = f"Control Center → Keyboard Shortcuts → “Add”. Command: {command}, then click it and press {keys}."
    elif "cinnamon" in desk:
        steps = (f"System Settings → Keyboard → Shortcuts → “Add custom shortcut”. Command: {command}, "
                 f"then set the keyboard binding to {keys}.")
    elif "lxqt" in desk:
        steps = f"Preferences → LXQt Settings → Shortcut Keys → “Add”. Command: {command}, shortcut {keys}."
    else:
        steps = f"Open your desktop's keyboard shortcut settings and add a custom shortcut: {command} → {keys}."
    return steps


def _desktop_entry(autostart: bool) -> str:
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        f"Name={APP_NAME}",
        "GenericName=Voice Typing",
        "Comment=Type with your voice in any app (offline + online)",
        f"Exec={vaani_command()} run",
        "Icon=vaani",
        "Terminal=false",
        "Categories=Utility;Accessibility;AudioVideo;",
        "Keywords=voice;dictation;speech;typing;whisper;",
        "StartupNotify=false",
    ]
    if autostart:
        lines += ["X-GNOME-Autostart-enabled=true", "X-GNOME-Autostart-Delay=5"]
    return "\n".join(lines) + "\n"


def _data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")


def install_launcher() -> Path:
    """Add Vaani to the app grid and install its icon (user-level, no root)."""
    apps = _data_home() / "applications"
    apps.mkdir(parents=True, exist_ok=True)
    entry = apps / "vaani.desktop"
    entry.write_text(_desktop_entry(False))
    if _ICON_SRC.exists():
        icon_dir = _data_home() / "icons/hicolor/scalable/apps"
        icon_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_ICON_SRC, icon_dir / "vaani.svg")
    return entry


def set_autostart(enabled: bool) -> None:
    path = paths.config_dir().parent / "autostart" / "vaani.desktop"
    if enabled:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_desktop_entry(True))
    else:
        path.unlink(missing_ok=True)


def notify(title: str, body: str = "") -> None:
    """Notification for CLI use (the GUI uses its tray icon instead)."""
    if shutil.which("notify-send"):
        subprocess.Popen(["notify-send", "--app-name", APP_NAME, "--icon", "audio-input-microphone", title, body],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
