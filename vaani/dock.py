"""Pin Vaani to the dock, taskbar or panel of the running desktop.

Every desktop stores its pinned apps differently, so each one has a small backend.
All of them keep what is already pinned and add Vaani next to it. A desktop without
a backend (or without a suitable panel) is left alone.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Callable, NamedTuple, Optional

from . import paths
from .desktop import LAUNCHER, current_desktop, gsettings, parse_list

log = logging.getLogger(__name__)

LATER = "You will see the change after you log in again."


class DockError(RuntimeError):
    """The panel could not be changed; the message says why."""


class Backend(NamedTuple):
    place: str  # what this desktop calls the place where apps are pinned
    set_pinned: Callable[[bool], Optional[str]]  # pins (True) or unpins Vaani, may return a note for the user


def _launcher_path() -> Path:
    return paths.data_home() / "applications" / LAUNCHER


def _with_vaani(apps: list[str], pin: bool) -> list[str]:
    """The pinned apps as they should be. The others stay where they are."""
    if not pin:
        return [app for app in apps if app != LAUNCHER]
    return apps if LAUNCHER in apps else [*apps, LAUNCHER]


def _text(file: Path) -> str:
    return file.read_text(encoding="utf-8") if file.exists() else ""


def _run(*args: str) -> str:
    return subprocess.run(args, capture_output=True, text=True, timeout=15, check=True).stdout.strip()


def _start(*args: str) -> None:
    """Start a panel that keeps running after Vaani's command has ended."""
    subprocess.Popen(args, start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _running(program: str) -> bool:
    """True if this user runs a program with this name."""
    return subprocess.run(["pgrep", "-x", "-u", str(os.getuid()), program],
                          capture_output=True, timeout=5, check=False).returncode == 0


def _signal(program: str, name: str) -> None:
    subprocess.run(["pkill", f"-{name}", "-x", "-u", str(os.getuid()), program], timeout=5, check=False)


def _wait(condition: Callable[[], bool], seconds: float) -> bool:
    """True as soon as the condition holds, False if it does not within this time."""
    deadline = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.25)
    return True


def _dbus_call(name: str, path: str, interface: str, method: str, signature: str = "", body: tuple = ()) -> tuple:
    from jeepney import DBusAddress, new_method_call
    from jeepney.io.blocking import open_dbus_connection

    address = DBusAddress(path, bus_name=name, interface=interface)
    with open_dbus_connection(bus="SESSION") as conn:
        reply = conn.send_and_get_reply(new_method_call(address, method, signature or None, body), timeout=15)
    if reply.header.message_type.name == "error":
        raise DockError(f"{name}: {reply.body[0] if reply.body else 'error'}")
    return reply.body


def _bus_owner(name: str) -> str:
    """Which connection has this name on the session bus, "" if none has."""
    bus = ("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus")
    try:
        return _dbus_call(*bus, "GetNameOwner", "s", (name,))[0]
    except DockError:
        return ""


# --- GNOME, Ubuntu: favourites of GNOME Shell --------------------------------

def _gnome(pin: bool) -> None:
    current = parse_list(gsettings("get", "org.gnome.shell", "favorite-apps"))
    wanted = _with_vaani(current, pin)
    if wanted != current:
        gsettings("set", "org.gnome.shell", "favorite-apps", str(wanted))


# --- KDE Plasma: launchers of the task manager -------------------------------

# An untouched task manager has no "launchers" entry and shows the built-in default,
# so that default is written back together with Vaani.
_KDE_SCRIPT = """
var app = "applications:%(launcher)s", pin = %(pin)s, found = 0;
var defaults = ["applications:systemsettings.desktop", "applications:org.kde.discover.desktop",
                "preferred://filemanager", "preferred://browser"];
panels().forEach(function (panel) {
    ["org.kde.plasma.icontasks", "org.kde.plasma.taskmanager"].forEach(function (type) {
        panel.widgets(type).forEach(function (widget) {
            widget.currentConfigGroup = ["General"];
            // Because the default is a list, the answer is one too. With a text as the default it would be
            // a joined text, in which the commas inside an entry (an app of two activities) are escaped.
            var value = widget.readConfig("launchers", type.indexOf("icontasks") > 0 ? defaults : []);
            if (typeof value === "string") { return; }
            found += 1;
            var list = Array.prototype.slice.call(value), at = list.indexOf(app);
            if (pin === (at >= 0)) { return; }
            if (pin) { list.push(app); } else { list.splice(at, 1); }
            widget.writeConfig("launchers", list);
            widget.reloadConfig();
        });
    });
});
print(found);
"""


def _kde(pin: bool) -> None:
    if pin:
        # Plasma looks new apps up in its app cache: refresh it, or the icon stays empty.
        # Both can be installed at once, and the one of the running Plasma is needed.
        for tool in filter(shutil.which, ("kbuildsycoca6", "kbuildsycoca5")):
            subprocess.run([tool], capture_output=True, timeout=30, check=False)
    script = _KDE_SCRIPT % {"launcher": LAUNCHER, "pin": "true" if pin else "false"}
    out = _dbus_call("org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell", "evaluateScript", "s", (script,))
    if out and str(out[0]).strip() == "0":
        raise DockError("no task manager found on the Plasma panel")


# --- Xfce: a launcher plugin on a panel ---------------------------------------

def _xfconf(*args: str) -> str:
    return _run("xfconf-query", "-c", "xfce4-panel", *args)


def _xfconf_list(path: str) -> list[str]:
    """The values of a list setting, none if it does not exist."""
    try:
        # A (translated) line that says how many values there are, an empty line, the values.
        return _xfconf("-p", path).partition("\n\n")[2].splitlines()
    except subprocess.CalledProcessError:
        return []


def _xfconf_save(path: str, kind: str, values: list) -> None:
    if values:
        _xfconf("-p", path, "-n", "--force-array", *(arg for v in values for arg in ("-t", kind, "-s", str(v))))
    else:
        _xfconf("-p", path, "-r")  # it cannot store an empty list, but a missing one means the same


def _xfce_folder(number: int) -> Path:
    return paths.config_home() / "xfce4" / "panel" / f"launcher-{number}"


def _xfce_pin(kinds: dict[int, str], panels: dict[str, list[int]], new: int) -> None:
    """Show plugin ``new`` with Vaani next to the launchers that are already there (the lower
    panel in the default layout), else next to the open windows, else at the end."""
    rows = {name: [kinds.get(n, "") for n in ids] for name, ids in panels.items()}
    panel = max(rows, key=lambda name: rows[name].count("launcher"))
    row = rows[panel]
    if "launcher" in row:
        at = len(row) - row[::-1].index("launcher")
    else:
        at = next((i for i, kind in enumerate(row) if kind in ("tasklist", "docklike")), len(row))
    folder = _xfce_folder(new)
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_launcher_path(), folder / LAUNCHER)
    _xfconf("-p", f"/plugins/plugin-{new}", "-n", "-t", "string", "-s", "launcher")
    _xfconf_save(f"/plugins/plugin-{new}/items", "string", [LAUNCHER])
    _xfconf_save(f"/panels/{panel}/plugin-ids", "int", [*panels[panel][:at], new, *panels[panel][at:]])
    _xfce_restart_panel()


def _xfce_unpin(panels: dict[str, list[int]], ours: dict[int, list[str]]) -> None:
    empty = []
    for number, items in ours.items():
        others = [item for item in items if item != LAUNCHER]
        if others:  # the user added other apps to this launcher: they stay
            _xfconf_save(f"/plugins/plugin-{number}/items", "string", others)
            (_xfce_folder(number) / LAUNCHER).unlink(missing_ok=True)
            continue
        for name, ids in panels.items():
            if number in ids:
                ids.remove(number)
                _xfconf_save(f"/panels/{name}/plugin-ids", "int", ids)
        empty.append(number)
    _xfce_restart_panel()
    for number in empty:  # only now: a panel that still shows the launcher would save it again
        _xfconf("-p", f"/plugins/plugin-{number}", "-r", "-R")
        shutil.rmtree(_xfce_folder(number), ignore_errors=True)


def _xfce_restart_panel() -> None:
    """The panel reads its plugins only when it starts. Ask it to restart itself:
    `xfce4-panel -r` can turn into the panel and would die together with us."""
    bus = ("org.xfce.Panel", "/org/xfce/Panel", "org.xfce.Panel")
    old = _bus_owner(bus[0])
    if not old:
        return
    _dbus_call(*bus, "Terminate", "b", (True,))
    if not _wait(lambda: _bus_owner(bus[0]) not in ("", old), 10):
        _start("xfce4-panel")  # never leave the user without a panel


def _xfce(pin: bool) -> None:
    kinds: dict[int, str] = {}  # number of each plugin → what it is
    for line in _xfconf("-p", "/plugins", "-l", "-v").splitlines():
        match = re.match(r"/plugins/plugin-(\d+)(\S*)\s*(.*)", line)
        if match:
            kinds.setdefault(int(match[1]), "")
            if not match[2]:
                kinds[int(match[1])] = match[3].strip()
    names = sorted(set(re.findall(r"^/panels/([^/\s]+)/", _xfconf("-p", "/panels", "-l"), re.MULTILINE)))
    panels = {name: [int(n) for n in _xfconf_list(f"/panels/{name}/plugin-ids")] for name in names}
    if not panels:
        raise DockError("no Xfce panel found")
    launchers = {n: _xfconf_list(f"/plugins/plugin-{n}/items") for n, kind in kinds.items() if kind == "launcher"}
    ours = {n: items for n, items in launchers.items() if LAUNCHER in items}
    shown = any(n in ids for n in ours for ids in panels.values())
    if pin and not shown:
        # A launcher of ours that no panel shows is left over from a pin that failed: use it.
        _xfce_pin(kinds, panels, next(iter(ours), max(kinds, default=0) + 1))
    elif ours and not pin:
        _xfce_unpin(panels, ours)


# --- MATE: a launcher object on a panel ---------------------------------------

_MATE_OBJECT = "org.mate.panel.object:/org/mate/panel/objects/vaani/"


def _mate(pin: bool) -> None:
    current = parse_list(gsettings("get", "org.mate.panel", "object-id-list"))
    if pin:
        if "vaani" in current:
            return
        panels = parse_list(gsettings("get", "org.mate.panel", "toplevel-id-list"))
        if not panels:
            raise DockError("no MATE panel found")
        # Next to the launchers that are already there, else on the first panel.
        panel = panels[0]
        for name in current:
            other = f"org.mate.panel.object:/org/mate/panel/objects/{name}/"
            if gsettings("get", other, "object-type").strip("'") == "launcher":
                where = gsettings("get", other, "toplevel-id").strip("'")
                panel = where if where in panels else panel
                break
        for key, value in (("object-type", "launcher"), ("launcher-location", str(_launcher_path())),
                           ("toplevel-id", panel), ("position", "400"), ("panel-right-stick", "false")):
            gsettings("set", _MATE_OBJECT, key, value)
        gsettings("set", "org.mate.panel", "object-id-list", str([*current, "vaani"]))
    elif "vaani" in current:
        gsettings("set", "org.mate.panel", "object-id-list", str([x for x in current if x != "vaani"]))
        gsettings("reset-recursively", _MATE_OBJECT)


# --- Budgie: pinned apps of the icon task list -------------------------------

def _budgie(pin: bool) -> None:
    schema, path = "com.solus-project.budgie-panel", "/com/solus-project/budgie-panel"
    found = changed = False
    for panel in parse_list(gsettings("get", schema, "panels")):
        for applet in parse_list(gsettings("get", f"{schema}.panel:{path}/panels/{{{panel}}}/", "applets")):
            name = gsettings("get", f"{schema}.applet:{path}/applets/{{{applet}}}/", "name")
            if name.strip("'") != "Icon Task List":
                continue
            found = True
            tasks = f"com.solus-project.icon-tasklist:{path}/instance/icon-tasklist/{{{applet}}}/"
            current = parse_list(gsettings("get", tasks, "pinned-launchers"))
            wanted = _with_vaani(current, pin)
            if wanted != current:
                gsettings("set", tasks, "pinned-launchers", str(wanted))
                changed = True
    if not found:
        raise DockError("no icon task list found on the Budgie panel")
    if changed and _running("budgie-panel"):
        _start("budgie-panel", "--replace")  # the task list reads its pinned apps only when it starts


# --- Cinnamon: pinned apps of the grouped window list ------------------------

def _cinnamon_reload(applet: str, pin: bool) -> Optional[str]:
    """The window list reads its pinned apps only when it starts, so have Cinnamon reload it,
    but not before Cinnamon has noticed the launcher: that takes a few seconds after an install."""
    bus = ("org.Cinnamon", "/org/Cinnamon", "org.Cinnamon")
    if not _bus_owner(bus[0]):
        return LATER
    known = f"!!imports.gi.Cinnamon.AppSystem.get_default().lookup_app('{LAUNCHER}')"
    if pin and not _wait(lambda: _dbus_call(*bus, "Eval", "s", (known,))[1] == "true", 10):
        return LATER  # it does not watch a launcher folder that was created after the login
    _dbus_call(*bus, "ReloadXlet", "ss", (applet, "APPLET"))
    return None


def _cinnamon(pin: bool) -> Optional[str]:
    applet = "grouped-window-list@cinnamon.org"
    found = changed = False
    for folder in (paths.config_home() / "cinnamon/spices" / applet, Path.home() / ".cinnamon/configs" / applet):
        for file in sorted(folder.glob("*.json")):
            data = json.loads(_text(file))
            entry = data.get("pinned-apps")
            if not isinstance(entry, dict):
                continue
            found = True
            current = entry.get("value", entry.get("default")) or []
            wanted = _with_vaani(current, pin)
            if wanted != current:
                entry["value"] = wanted
                paths.write_file(file, json.dumps(data, indent=4, ensure_ascii=False))
                changed = True
    if not found:
        raise DockError("no grouped window list found on the Cinnamon panel")
    if not changed:
        return None
    try:
        return _cinnamon_reload(applet, pin)
    except Exception:  # the setting is saved, only the reload failed
        log.debug("Could not reload the Cinnamon window list", exc_info=True)
        return LATER


# --- LXQt: the quick launch plugin -------------------------------------------

# The panel keeps its settings in an INI file of Qt. What the user has never changed is not in
# there: Qt takes it, key by key, from the system-wide files. So a setting is looked up in all of
# these files, and only Vaani's own lines are changed, in the user's file.

_LXQT_BAR = "quicklaunch_vaani"  # the quick launch plugin that Vaani adds if the panel has none
_LXQT_PANEL = "lxqt-panel"
_LXQT_SESSION = ("org.lxqt.session", "/LXQtSession", "org.lxqt.session")


def _ini_read(texts: list[str]) -> dict[str, dict[str, str]]:
    """The settings of these INI files, by section and key. An earlier file counts more."""
    settings: dict[str, dict[str, str]] = {}
    for text in reversed(texts):
        section = "General"
        for line in text.splitlines():
            if line.startswith("[") and line.rstrip().endswith("]"):
                section = line.strip()[1:-1]
            elif "=" in line:
                key, value = line.split("=", 1)
                settings.setdefault(section, {})[key.strip()] = value.strip()
    return settings


def _ini_replace(text: str, section: str, prefix: str, new: list[str]) -> str:
    """Put these lines in a section, in place of the settings whose name starts with ``prefix``.
    A section that has nothing in it afterwards is removed."""
    lines, head = text.splitlines(), f"[{section}]"
    if head not in lines:
        lines += ["", head]
    start = lines.index(head)
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("[")), len(lines))
    body = new + [line for line in lines[start + 1:end] if not line.lstrip().startswith(prefix)]
    lines[start:end] = [head, *body] if any(body) else []
    return "\n".join(lines) + "\n"


def _lxqt_apps(bar: dict[str, str]) -> list[dict[str, str]]:
    """The icons of a quick launch plugin. Qt numbers them, and may write 10 before 2."""
    apps = []
    for number in range(1, int(bar.get("apps\\size") or 0) + 1):
        start = f"apps\\{number}\\"
        apps.append({key[len(start):]: value for key, value in bar.items() if key.startswith(start)})
    return apps


def _lxqt_save_apps(text: str, bar: str, apps: list[dict[str, str]]) -> str:
    lines = [f"apps\\{number}\\{key}={value}" for number, app in enumerate(apps, 1) for key, value in app.items()]
    return _ini_replace(text, bar, "apps\\", [*lines, f"apps\\size={len(apps)}"])


def _lxqt_edit(user: str, system: list[str], pin: bool, launcher: str) -> str:
    """The user's panel settings with Vaani added to, or removed from, the quick launch plugin."""
    settings = _ini_read([user, *system])

    def names(section: str, key: str) -> list[str]:
        return [x.strip() for x in settings.get(section, {}).get(key, "").split(",") if x.strip()]

    def save_plugins(text: str, panel: str, plugins: list[str]) -> str:
        return _ini_replace(text, panel, "plugins", ["plugins=" + ", ".join(plugins)])

    def is_vaani(app: dict[str, str]) -> bool:
        return app.get("desktop", "").endswith("/" + LAUNCHER)

    # A plugin that no panel lists is not on the screen, even if it still has settings.
    panels = {panel: names(panel, "plugins") for panel in names("General", "panels") or ["panel1"]}
    kinds = {name: settings.get(name, {}).get("type", "") for plugins in panels.values() for name in plugins}
    bars = {name: _lxqt_apps(settings[name]) for name, kind in kinds.items() if kind == "quicklaunch"}
    if pin == any(is_vaani(app) for apps in bars.values() for app in apps):
        return user
    if pin and bars:
        bar, apps = next(iter(bars.items()))
        return _lxqt_save_apps(user, bar, [*apps, {"desktop": launcher}])
    if pin:
        panel = next((name for name, plugins in panels.items() if plugins), None)
        if panel is None:
            raise DockError("no LXQt panel found")
        plugins = panels[panel]
        at = next((i for i, name in enumerate(plugins) if kinds[name] == "taskbar"), len(plugins))
        user = save_plugins(user, panel, [*plugins[:at], _LXQT_BAR, *plugins[at:]])
        user = _ini_replace(user, _LXQT_BAR, "", ["alignment=Left", "type=quicklaunch"])
        return _lxqt_save_apps(user, _LXQT_BAR, [{"desktop": launcher}])
    for bar, apps in bars.items():
        left = [app for app in apps if not is_vaani(app)]
        if left or bar != _LXQT_BAR:
            user = _lxqt_save_apps(user, bar, left) if left != apps else user
            continue
        user = _ini_replace(user, _LXQT_BAR, "", [])  # nothing else is in the plugin that Vaani added
        for panel, plugins in panels.items():
            if _LXQT_BAR in plugins:
                user = save_plugins(user, panel, [name for name in plugins if name != _LXQT_BAR])
    return user


def _lxqt_session_runs_panel() -> bool:
    """True if the LXQt session started the panel and looks after it, as it normally does."""
    try:
        return f"{_LXQT_PANEL}.desktop" in _dbus_call(*_LXQT_SESSION, "listModules")[0][1]
    except DockError:  # there is no LXQt session, somebody started the panel by hand
        return False


def _lxqt(pin: bool) -> None:
    file = paths.config_home() / "lxqt" / "panel.conf"
    system = [_text(Path(folder) / "lxqt" / "panel.conf")
              for folder in (os.environ.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":")]

    def edited() -> str:
        return _lxqt_edit(_text(file), system, pin, str(_launcher_path()))

    if edited() == _text(file):
        return
    running = _running(_LXQT_PANEL)
    session = running and _lxqt_session_runs_panel()
    module = (f"{_LXQT_PANEL}.desktop",)
    try:
        # The panel saves its settings when it quits, so change them only once it is gone.
        if session:
            _dbus_call(*_LXQT_SESSION, "stopModule", "s", module)
        elif running:
            _signal(_LXQT_PANEL, "TERM")
        if not _wait(lambda: not _running(_LXQT_PANEL), 30):  # normally less than a second
            _signal(_LXQT_PANEL, "KILL")  # it hangs, and has already left the screen
            _wait(lambda: not _running(_LXQT_PANEL), 5)
        paths.write_file(file, edited())
    finally:  # never leave the user without a panel
        if session:
            _dbus_call(*_LXQT_SESSION, "startModule", "s", module)
        elif running:
            _start(_LXQT_PANEL)


# --- The desktop that is running ----------------------------------------------

_BACKENDS = {
    "budgie": Backend("panel", _budgie),
    "gnome": Backend("dock", _gnome),
    "kde": Backend("taskbar", _kde),
    "xfce": Backend("panel", _xfce),
    "mate": Backend("panel", _mate),
    "cinnamon": Backend("panel", _cinnamon),
    "lxqt": Backend("panel", _lxqt),
}


def _desktop() -> str:
    """The key of the running desktop in _BACKENDS, "" if it has no backend."""
    # XDG_CURRENT_DESKTOP can list several names ("ubuntu:GNOME", "X-Cinnamon"). "Budgie:GNOME" has
    # its own panel, so the first name that we know counts. Without any name (e.g. over SSH) we
    # cannot know which settings are really in use.
    names = [name.removeprefix("x-") for name in current_desktop().split(":")]
    return next((name for name in names if name in _BACKENDS), "")


def available() -> bool:
    return bool(_desktop())


def place() -> str:
    """What this desktop calls the place where Vaani is pinned."""
    return _BACKENDS[_desktop()].place if available() else "dock"


def _marker() -> Path:
    """Lists the desktops on which Vaani has been pinned or unpinned."""
    return paths.data_dir() / "dock_pinned"


def was_set() -> bool:
    """True once Vaani has been pinned or unpinned on this desktop. From then on it is
    the user's choice, which an upgrade must not change."""
    return _desktop() in _text(_marker()).split()


def set_pinned(pin: bool) -> Optional[str]:
    """Pin or unpin Vaani; raises DockError if the desktop does not allow it.

    Returns a note for the user if there is something to know, e.g. that it shows later."""
    if not available():
        raise DockError("this desktop is not supported")
    if pin and not _launcher_path().exists():
        raise DockError("Vaani is not in the app menu yet, run `vaani install` first")
    try:
        note = _BACKENDS[_desktop()].set_pinned(pin)
    except DockError:
        raise
    except subprocess.CalledProcessError as exc:
        raise DockError((exc.stderr or str(exc)).strip()) from exc
    except Exception as exc:  # missing tool, no D-Bus session, unreadable config…
        raise DockError(str(exc)) from exc
    if not was_set():
        paths.write_file(_marker(), f"{_text(_marker())}{_desktop()}\n")
    return note
