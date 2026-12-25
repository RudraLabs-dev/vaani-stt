"""Desktop integration: keyboard shortcut (automatic on GNOME and Budgie, instructions
elsewhere), autostart, launcher, notifications."""

from __future__ import annotations

import ast
import logging
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

from . import APP_NAME, paths

log = logging.getLogger(__name__)

LAUNCHER = "vaani.desktop"
_ICON_SRC = Path(__file__).resolve().parent / "resources" / "vaani.svg"


def vaani_command() -> str:
    """Absolute command that starts this installation of Vaani."""
    exe = shutil.which("vaani")
    if exe:
        return shlex.quote(exe)
    return f"{shlex.quote(sys.executable)} -m vaani"


def gsettings(*args: str) -> str:
    return subprocess.run(["gsettings", *args], capture_output=True, text=True, timeout=5, check=True).stdout.strip()


def parse_list(value: str) -> list[str]:
    """A list of texts as gsettings prints it. Raises ValueError for anything else: a list that
    was not really read must never be written back, it would delete what the user has there."""
    try:
        parsed = ast.literal_eval(value.strip().removeprefix("@as").strip())
    except SyntaxError as exc:
        raise ValueError(f"not a list: {value!r}") from exc
    if not isinstance(parsed, list):
        raise ValueError(f"not a list: {value!r}")
    return [str(v) for v in parsed]


def current_desktop() -> str:
    return (os.environ.get("XDG_CURRENT_DESKTOP") or "").lower()


# --------------------------------------------------------------------------
# Keyboard shortcut
# --------------------------------------------------------------------------

# Desktops whose custom shortcuts are entries in the media-keys settings of GNOME.
_GSD_DESKTOPS = ("gnome", "unity", "budgie", "pantheon")
_GNOME_KEYS = "org.gnome.settings-daemon.plugins.media-keys"
# Since 10.10 Budgie has its own copy of these settings, and does not read GNOME's any more.
_BUDGIE_KEYS = "org.buddiesofbudgie.settings-daemon.plugins.media-keys"


def _shortcut_schema() -> Optional[str]:
    """The settings in which this desktop looks for custom shortcuts, None if Vaani cannot set one.

    Other desktops (Xubuntu, Kubuntu, …) may have the GNOME schemas installed
    too, but ignore them, so the desktop name decides. With no desktop name
    (e.g. over SSH) the schema check alone decides."""
    desk = current_desktop()
    if desk and not any(d in desk for d in _GSD_DESKTOPS):
        return None
    for schema in (_BUDGIE_KEYS, _GNOME_KEYS) if "budgie" in desk else (_GNOME_KEYS,):
        try:
            gsettings("get", schema, "custom-keybindings")
            return schema
        except (OSError, subprocess.SubprocessError):  # no gsettings, or no such schema
            continue
    return None


def _shortcut_path(schema: str) -> str:
    # Budgie forgets a deleted shortcut only if its name contains "custom".
    name = "custom-vaani" if schema == _BUDGIE_KEYS else "vaani"
    return f"/{schema.replace('.', '/')}/custom-keybindings/{name}/"


def _keys(binding: str) -> tuple[frozenset[str], str]:
    """What a shortcut means, however it is written: '<Primary><Super>h' is '<super><ctrl>H'."""
    mods = re.findall(r"<([^<>]+)>", binding.lower())
    return frozenset("control" if m in ("ctrl", "primary") else m for m in mods), binding.rsplit(">", 1)[-1].lower()


def can_set_shortcut() -> bool:
    """True if a shortcut that Vaani sets will actually work on this desktop."""
    return _shortcut_schema() is not None


def shortcut_conflicts(binding: str) -> list[str]:
    """Names of the shortcuts of this desktop that already use the keys of ``binding``."""
    schema, wanted = _shortcut_schema(), _keys(binding)
    if schema is None:
        return []
    hits = []
    for name in ("org.gnome.desktop.wm.keybindings", "org.gnome.shell.keybindings",
                 "org.gnome.mutter.keybindings", "com.solus-project.budgie-wm", schema):
        try:
            lines = gsettings("list-recursively", name).splitlines()
        except (OSError, subprocess.SubprocessError):
            continue  # this desktop does not have it
        for line in lines:
            _name, key, value = (line.split(" ", 2) + ["", ""])[:3]
            if wanted in map(_keys, re.findall(r"'([^']+)'", value)):
                hits.append(f"{key} ({name.rsplit('.', 1)[-1]})")
    for path in parse_list(gsettings("get", schema, "custom-keybindings")):
        entry = f"{schema}.custom-keybinding:{path}"
        if path != _shortcut_path(schema) and _keys(gsettings("get", entry, "binding").strip("'")) == wanted:
            hits.append(gsettings("get", entry, "name").strip("'") or path)
    return hits


def register_shortcut(binding: str) -> None:
    """Create or update a custom shortcut that runs ``vaani toggle``."""
    schema = _shortcut_schema()
    if schema is None:
        raise RuntimeError("Vaani cannot set the shortcut on this desktop")
    path = _shortcut_path(schema)
    for key, value in (("name", f"{APP_NAME} voice typing"), ("command", f"{vaani_command()} toggle"),
                       ("binding", binding)):
        gsettings("set", f"{schema}.custom-keybinding:{path}", key, value)
    # The desktop reads the entry when it appears in this list, so it must be complete by then.
    current = parse_list(gsettings("get", schema, "custom-keybindings"))
    if path not in current:
        gsettings("set", schema, "custom-keybindings", str([*current, path]))


def unregister_shortcut() -> None:
    schema = _shortcut_schema()
    if schema is None:
        return
    path = _shortcut_path(schema)
    current = parse_list(gsettings("get", schema, "custom-keybindings"))
    if path in current:
        gsettings("set", schema, "custom-keybindings", str([other for other in current if other != path]))
    gsettings("reset-recursively", f"{schema}.custom-keybinding:{path}")


def registered_shortcut() -> str:
    """The keys that start Vaani on this desktop, "" if Vaani has not set any."""
    schema = _shortcut_schema()
    if schema is None:
        return ""
    path = _shortcut_path(schema)
    try:
        if path in parse_list(gsettings("get", schema, "custom-keybindings")):
            return gsettings("get", f"{schema}.custom-keybinding:{path}", "binding").strip("'")
    except (OSError, ValueError, subprocess.SubprocessError):
        log.debug("Could not read the keyboard shortcut", exc_info=True)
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


# --------------------------------------------------------------------------
# Launcher, autostart, notifications
# --------------------------------------------------------------------------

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


def install_launcher() -> Path:
    """Add Vaani to the app grid and install its icon (user-level, no root)."""
    apps = paths.data_home() / "applications"
    apps.mkdir(parents=True, exist_ok=True)
    entry = apps / LAUNCHER
    entry.write_text(_desktop_entry(False))
    if _ICON_SRC.exists():
        icon_dir = paths.data_home() / "icons/hicolor/scalable/apps"
        icon_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_ICON_SRC, icon_dir / "vaani.svg")
    return entry


def set_autostart(enabled: bool) -> None:
    path = paths.config_home() / "autostart" / LAUNCHER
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
