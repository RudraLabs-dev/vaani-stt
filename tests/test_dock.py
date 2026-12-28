"""Pinning Vaani to the dock, taskbar or panel of each desktop.

No desktop needed: each test has a small fake of the settings that a panel keeps, and
of what it does with them. What matters most: nothing of the user's gets lost.
"""

import json
import subprocess
from itertools import pairwise

import pytest

from vaani import cli, desktop, dock

VAANI = "/home/u/.local/share/applications/vaani.desktop"


@pytest.fixture
def home(monkeypatch, tmp_path):
    """An empty home directory in which Vaani's launcher is installed."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    launcher = tmp_path / "data/applications/vaani.desktop"
    launcher.parent.mkdir(parents=True)
    launcher.write_text("[Desktop Entry]")
    return tmp_path


@pytest.fixture
def favourites(monkeypatch, home):
    """A GNOME dock with two apps; returns the current favourites."""
    apps = ["firefox.desktop", "org.gnome.Nautilus.desktop"]

    def gsettings(*args):
        if args[0] == "set":
            apps[:] = desktop.parse_list(args[3])
        return str(apps)

    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:GNOME")
    monkeypatch.setattr(dock, "gsettings", gsettings)
    return apps


# --- All desktops -------------------------------------------------------------

@pytest.mark.parametrize("name, place", [
    ("ubuntu:GNOME", "dock"), ("KDE", "taskbar"), ("XFCE", "panel"), ("MATE", "panel"),
    ("X-Cinnamon", "panel"), ("LXQt", "panel"), ("Budgie", "panel"), ("sway", None), ("", None),
])
def test_each_desktop_has_its_backend(monkeypatch, name, place):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", name)
    assert dock.available() == (place is not None)
    assert dock.place() == (place or "dock")


def test_budgie_has_its_own_panel_not_the_gnome_dock(monkeypatch):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Budgie:GNOME")
    assert dock._desktop() == "budgie" and dock.place() == "panel"


def test_pin_keeps_the_other_apps(favourites):
    assert not dock.was_set()
    dock.set_pinned(True)
    dock.set_pinned(True)  # no duplicate
    assert dock.was_set()
    assert favourites == ["firefox.desktop", "org.gnome.Nautilus.desktop", "vaani.desktop"]
    dock.set_pinned(False)
    assert favourites == ["firefox.desktop", "org.gnome.Nautilus.desktop"]


def test_upgrade_does_not_pin_again_after_the_user_unpinned(favourites, monkeypatch):
    monkeypatch.setattr(desktop, "registered_shortcut", lambda: "<Control><Super>h")
    install = cli.argparse.Namespace(autostart=False, no_system_packages=True)
    cli.cmd_install(install)
    assert "vaani.desktop" in favourites
    favourites.remove("vaani.desktop")
    cli.cmd_install(install)
    assert "vaani.desktop" not in favourites


def test_each_desktop_is_remembered_by_itself(favourites, monkeypatch):
    dock.set_pinned(True)
    monkeypatch.setitem(dock._BACKENDS, "mate", dock.Backend("panel", lambda pin: None))
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "MATE")
    assert not dock.was_set()
    dock.set_pinned(True)
    dock.set_pinned(False)
    assert dock._marker().read_text().split() == ["gnome", "mate"]


def test_nothing_is_pinned_before_vaani_is_installed(favourites, home):
    (home / "data/applications/vaani.desktop").unlink()
    with pytest.raises(dock.DockError, match="vaani install"):
        dock.set_pinned(True)
    assert "vaani.desktop" not in favourites and not dock.was_set()


@pytest.mark.parametrize("error, message", [
    (FileNotFoundError("gsettings"), "gsettings"),
    (subprocess.CalledProcessError(1, "gsettings", stderr="No such schema\n"), "No such schema"),
    (dock.DockError("no panel found"), "no panel found"),
])
def test_failed_pin_is_reported_and_tried_again_next_time(favourites, monkeypatch, capsys, error, message):
    def broken(_pin):
        raise error

    monkeypatch.setitem(dock._BACKENDS, "gnome", dock.Backend("dock", broken))
    assert cli.cmd_dock(cli.argparse.Namespace(remove=False)) == 1
    out = capsys.readouterr().out
    assert f"({message})" in out and "by hand" in out
    assert not dock.was_set()


# --- KDE Plasma ---------------------------------------------------------------

# What Plasma offers to a script. A setting is a text in its file; readConfig() turns it into a list
# only if the default is a list, and otherwise leaves the commas inside an entry escaped.
PLASMA = r"""
var stored = %s, printed = [];
var widget = {
    readConfig: function (_key, fallback) {
        if (stored === null) { return typeof fallback === "string" ? fallback : fallback.slice(); }
        if (typeof fallback === "string") {
            return stored.map(function (x) { return x.replace(/,/g, "\\,"); }).join(",");
        }
        return stored.slice();
    },
    writeConfig: function (_key, value) { stored = value; },
    reloadConfig: function () {}
};
function panels() {
    return [{ widgets: function (type) { return type === "org.kde.plasma.icontasks" ? [widget] : []; } }];
}
function print(text) { printed.push(text); }
"""


@pytest.fixture
def plasma(monkeypatch, home, qapp):
    """Runs the script that Vaani sends to Plasma, in a JavaScript engine like Plasma's."""
    try:
        from PySide6 import QtQml
    except ImportError as error:  # it is not installed, or lacks a system library
        pytest.skip(str(error))
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    monkeypatch.setattr(dock.shutil, "which", lambda _tool: None)

    def run(pin, stored):
        engine = QtQml.QJSEngine()
        engine.evaluate(PLASMA % json.dumps(stored))

        def evaluate_script(_name, _path, _interface, method, _signature, body):
            assert method == "evaluateScript"
            result = engine.evaluate(body[0])
            assert not result.isError(), result.toString()
            return (engine.evaluate("printed.join('')").toString(),)

        monkeypatch.setattr(dock, "_dbus_call", evaluate_script)
        dock.set_pinned(pin)
        return json.loads(engine.evaluate("JSON.stringify(stored)").toString())

    return run


def test_kde_pins_next_to_the_built_in_launchers(plasma):
    pinned = plasma(True, None)  # a task manager that was never changed has no setting of its own
    assert pinned[-1] == "applications:vaani.desktop" and "preferred://browser" in pinned and len(pinned) == 5


def test_kde_keeps_a_launcher_of_several_activities(plasma):
    apps = ["[aaaa-1,bbbb-2]\napplications:org.kde.dolphin.desktop", "preferred://browser"]
    pinned = plasma(True, apps)
    assert pinned == [*apps, "applications:vaani.desktop"]
    assert plasma(True, pinned) == pinned
    assert plasma(False, pinned) == apps
    assert plasma(False, apps) == apps


# --- Budgie -------------------------------------------------------------------

def test_budgie_pins_in_every_icon_task_list(home, monkeypatch):
    path = "/com/solus-project/budgie-panel"
    settings = {("com.solus-project.budgie-panel", "panels"): "['p1']",
                (f"com.solus-project.budgie-panel.panel:{path}/panels/{{p1}}/", "applets"): "['a1', 'a2']",
                (f"com.solus-project.budgie-panel.applet:{path}/applets/{{a1}}/", "name"): "'Clock'",
                (f"com.solus-project.budgie-panel.applet:{path}/applets/{{a2}}/", "name"): "'Icon Task List'"}
    tasks = (f"com.solus-project.icon-tasklist:{path}/instance/icon-tasklist/{{a2}}/", "pinned-launchers")
    settings[tasks] = "['firefox.desktop']"

    def gsettings(action, schema, key, *value):
        if action == "set":
            settings[schema, key] = value[0]
        return settings[schema, key]

    started = []
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Budgie")
    monkeypatch.setattr(dock, "gsettings", gsettings)
    monkeypatch.setattr(dock, "_running", lambda _program: True)
    monkeypatch.setattr(dock, "_start", lambda *args: started.append(args))
    dock.set_pinned(True)
    dock.set_pinned(True)  # nothing to change: the panel is left alone
    assert settings[tasks] == "['firefox.desktop', 'vaani.desktop']" and len(started) == 1
    dock.set_pinned(False)
    assert settings[tasks] == "['firefox.desktop']" and len(started) == 2


# --- Xfce ---------------------------------------------------------------------

class FakeXfconf:
    """The panel settings behind `xfconf-query`: a text, or a list of texts, for each path."""

    def __init__(self, panels, kinds):
        self.values = {f"/plugins/plugin-{n}": kind for n, kind in kinds.items()}
        self.values.update({f"/panels/{name}/plugin-ids": [str(n) for n in ids] for name, ids in panels.items()})
        self.values["/panels/panel-1/position"] = "p=6;x=0;y=0"
        self.values["/panels/dark-mode"] = "true"
        self.shown = set()  # the plugins that the running panel has loaded

    def __call__(self, _p, path, *args):
        if "-l" in args:
            found = {key: value for key, value in self.values.items() if key.startswith(path + "/")}
            shown = {key: "<<UNSUPPORTED>>" if isinstance(value, list) else value for key, value in found.items()}
            return "\n".join(f"{key:<30} {shown[key]}" if "-v" in args else key for key in found)
        if "-r" in args:
            assert path not in {f"/plugins/plugin-{n}" for n in self.shown}, "the running panel would save it again"
            for key in [key for key in self.values if key == path or ("-R" in args and key.startswith(path + "/"))]:
                del self.values[key]
            return ""
        if "-n" in args:
            new = [value for flag, value in pairwise(args) if flag == "-s"]
            assert new, "xfconf-query ignores an empty list"
            self.values[path] = new if "--force-array" in args else new[0]
            return ""
        if path not in self.values:
            raise subprocess.CalledProcessError(1, "xfconf-query", stderr=f'Property "{path}" does not exist')
        value = self.values[path]
        if isinstance(value, list):
            return f"Value is an array with {len(value)} items:\n\n" + "\n".join(value)
        return value

    def panel(self, name):
        return [int(n) for n in self.values.get(f"/panels/{name}/plugin-ids", [])]


@pytest.fixture
def xfce(monkeypatch, home):
    def start(panels, kinds):
        xfconf = FakeXfconf(panels, kinds)
        xfconf.restarts = 0

        def restart():
            xfconf.restarts += 1
            xfconf.shown = {n for name in panels for n in xfconf.panel(name)}

        monkeypatch.setenv("XDG_CURRENT_DESKTOP", "XFCE")
        monkeypatch.setattr(dock, "_xfconf", xfconf)
        monkeypatch.setattr(dock, "_xfce_restart_panel", restart)
        return xfconf

    return start


def test_xfce_pins_next_to_the_launchers_of_the_lower_panel(xfce, home):
    xfconf = xfce({"panel-1": [1, 2], "panel-2": [3, 4, 5, 6]}, {
        1: "applicationsmenu", 2: "tasklist", 3: "showdesktop", 4: "launcher", 5: "launcher", 6: "directorymenu"})
    before = dict(xfconf.values)
    dock.set_pinned(True)
    dock.set_pinned(True)
    assert xfconf.panel("panel-1") == [1, 2] and xfconf.panel("panel-2") == [3, 4, 5, 7, 6]
    assert xfconf.values["/plugins/plugin-7/items"] == ["vaani.desktop"] and xfconf.restarts == 1
    folder = home / "config/xfce4/panel/launcher-7"
    assert (folder / "vaani.desktop").exists()
    dock.set_pinned(False)
    assert xfconf.values == before and not folder.exists() and xfconf.restarts == 2


def test_xfce_without_launchers_pins_before_the_open_windows(xfce):
    xfconf = xfce({"panel-1": [1, 2, 3]}, {1: "applicationsmenu", 2: "tasklist", 3: "clock"})
    dock.set_pinned(True)
    assert xfconf.panel("panel-1") == [1, 4, 2, 3]


def test_xfce_keeps_a_launcher_to_which_the_user_added_an_app(xfce, home):
    xfconf = xfce({"panel-1": [1]}, {1: "tasklist"})
    dock.set_pinned(True)
    xfconf.values["/plugins/plugin-2/items"] = ["vaani.desktop", "firefox.desktop"]
    dock.set_pinned(False)
    assert xfconf.panel("panel-1") == [2, 1]
    assert xfconf.values["/plugins/plugin-2/items"] == ["firefox.desktop"]
    assert not (home / "config/xfce4/panel/launcher-2/vaani.desktop").exists()


def test_xfce_panel_with_nothing_but_vaani(xfce):
    xfconf = xfce({"panel-1": []}, {})
    dock.set_pinned(True)
    assert xfconf.panel("panel-1") == [1]
    dock.set_pinned(False)
    assert xfconf.panel("panel-1") == []


def test_xfce_uses_the_leftovers_of_a_pin_that_failed(xfce):
    # the launcher was made, but it never got a place on a panel: Vaani is not pinned
    xfconf = xfce({"panel-1": [1]}, {1: "tasklist", 2: "launcher"})
    xfconf.values["/plugins/plugin-2/items"] = ["vaani.desktop"]
    dock.set_pinned(True)
    assert xfconf.panel("panel-1") == [2, 1] and "/plugins/plugin-3" not in xfconf.values


# --- Cinnamon -----------------------------------------------------------------

def test_cinnamon_pin_keeps_other_settings(home, monkeypatch):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "X-Cinnamon")
    monkeypatch.setattr(dock, "_bus_owner", lambda _name: "")
    with pytest.raises(dock.DockError, match="window list"):
        dock.set_pinned(True)
    file = home / "config/cinnamon/spices/grouped-window-list@cinnamon.org/2.json"
    file.parent.mkdir(parents=True)
    file.write_text(json.dumps({"pinned-apps": {"default": ["nemo.desktop"], "value": ["nemo.desktop"]}, "x": 1}))
    assert dock.set_pinned(True) == dock.LATER  # Cinnamon is not running here
    assert dock.set_pinned(True) is None
    assert json.loads(file.read_text())["pinned-apps"]["value"] == ["nemo.desktop", "vaani.desktop"]
    dock.set_pinned(False)
    data = json.loads(file.read_text())
    assert data["pinned-apps"]["value"] == ["nemo.desktop"] and data["x"] == 1


# --- LXQt ---------------------------------------------------------------------

SYSTEM = """panels=panel1

[panel1]
plugins=fancymenu,quicklaunch,taskbar,worldclock
position=Bottom

[quicklaunch]
type=quicklaunch
alignment=Left

[taskbar]
type=taskbar
"""


def pinned_apps(user, system=SYSTEM, bar="quicklaunch"):
    return dock._lxqt_apps(dock._ini_read([user, system]).get(bar, {}))


def test_lxqt_changes_only_its_own_lines_in_the_file_of_the_user():
    # What the user never changed is not in this file: Qt takes it from the system-wide one.
    user = "[General]\n__userfile__=true\n\n[panel1]\npanelSize=48\nposition=Top\n"
    pinned = dock._lxqt_edit(user, [SYSTEM], True, VAANI)
    assert pinned == user + f"\n[quicklaunch]\napps\\1\\desktop={VAANI}\napps\\size=1\n"
    assert dock._lxqt_edit(pinned, [SYSTEM], True, VAANI) == pinned
    assert pinned_apps(dock._lxqt_edit(pinned, [SYSTEM], False, VAANI)) == []


def test_lxqt_without_a_file_of_the_user():
    pinned = dock._lxqt_edit("", [SYSTEM], True, VAANI)
    assert pinned_apps(pinned) == [{"desktop": VAANI}] and "plugins" not in pinned
    assert dock._lxqt_edit("", [SYSTEM], False, VAANI) == ""


def test_lxqt_keeps_every_icon_and_its_place():
    apps = [f"apps\\{n}\\desktop=/usr/share/applications/app{n}.desktop" for n in range(1, 11)]
    # Qt sorts by text (1, 10, 2, …), keeps icons that are no apps, and leaves old numbers behind
    apps[2] = "apps\\3\\name=Notes\napps\\3\\exec=notes --new\napps\\3\\icon=notes"
    apps[3] = "apps\\4\\file=/home/u/list.pdf"
    user = "[quicklaunch]\nalignment=Left\n" + "\n".join(sorted(apps)) \
        + "\napps\\12\\desktop=/usr/share/applications/old.desktop\napps\\size=10\n"
    before = pinned_apps(user)
    assert [app["desktop"] for app in before[7:]] == [f"/usr/share/applications/app{n}.desktop" for n in (8, 9, 10)]
    assert before[2] == {"name": "Notes", "exec": "notes --new", "icon": "notes"}

    pinned = dock._lxqt_edit(user, [SYSTEM], True, VAANI)
    assert pinned_apps(pinned) == [*before, {"desktop": VAANI}] and "old.desktop" not in pinned
    assert pinned_apps(dock._lxqt_edit(pinned, [SYSTEM], False, VAANI)) == before


def test_lxqt_adds_a_quick_launch_bar_and_takes_it_away_again():
    user = "[panel1]\nplugins = fancymenu, taskbar\nposition=Top\n"
    pinned = dock._lxqt_edit(user, [SYSTEM], True, VAANI)
    settings = dock._ini_read([pinned])
    assert settings["panel1"] == {"plugins": "fancymenu, quicklaunch_vaani, taskbar", "position": "Top"}
    assert settings["quicklaunch_vaani"] == {
        "type": "quicklaunch", "alignment": "Left", "apps\\1\\desktop": VAANI, "apps\\size": "1"}
    unpinned = dock._lxqt_edit(pinned, [SYSTEM], False, VAANI)
    assert dock._ini_read([unpinned]) == {"panel1": {"plugins": "fancymenu, taskbar", "position": "Top"}}


def test_lxqt_bar_that_is_on_no_panel_does_not_count():
    user = f"[panel1]\nplugins=taskbar\n\n[quicklaunch]\ntype=quicklaunch\napps\\1\\desktop={VAANI}\napps\\size=1\n"
    pinned = dock._lxqt_edit(user, [SYSTEM], True, VAANI)
    assert dock._ini_read([pinned])["panel1"]["plugins"] == "quicklaunch_vaani, taskbar"


def test_lxqt_without_a_panel():
    with pytest.raises(dock.DockError, match="no LXQt panel"):
        dock._lxqt_edit("", [], True, VAANI)


class FakeLxqt:
    """An LXQt panel, started by the session or by hand. It saves its settings when it quits."""

    def __init__(self, file, by_session=True, hangs=False):
        self.file, self.by_session, self.hangs = file, by_session, hangs
        self.runs, self.log = True, []

    def quit(self):
        if not self.hangs:
            self.runs = False
            self.file.write_text(self.file.read_text() + "opacity=80\n")

    def signal(self, _program, name):
        self.log.append(name)
        if name == "KILL":
            self.runs = False
        else:
            self.quit()

    def start(self, *_args):
        self.log.append("start")
        self.runs = True

    def dbus(self, name, _path, _interface, method, _signature="", body=()):
        if name != "org.lxqt.session" or not self.by_session:
            raise dock.DockError(f"{name} is not there")
        if method == "listModules":
            return (("as", ["lxqt-panel.desktop", "lxqt-runner.desktop"]),)
        assert body == ("lxqt-panel.desktop",)
        self.log.append(method)
        if method == "stopModule":
            self.quit()
        else:
            self.runs = True
        return ()


@pytest.mark.parametrize("by_session, hangs, steps", [
    (True, False, ["stopModule", "startModule"]), (False, False, ["TERM", "start"]),
    (True, True, ["stopModule", "KILL", "startModule"]), (False, True, ["TERM", "KILL", "start"]),
])
def test_lxqt_changes_the_file_only_while_no_panel_runs(home, monkeypatch, by_session, hangs, steps):
    file = home / "config/lxqt/panel.conf"
    file.parent.mkdir(parents=True)
    file.write_text("[panel1]\npanelSize=48\n")
    (home / "etc/lxqt").mkdir(parents=True)
    (home / "etc/lxqt/panel.conf").write_text(SYSTEM)
    panel = FakeLxqt(file, by_session, hangs)

    def write_file(path, text):
        assert not panel.runs, "the panel would overwrite the file when it quits"
        path.write_text(text)

    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "LXQt")
    monkeypatch.setenv("XDG_CONFIG_DIRS", f"{home / 'nothing'}:{home / 'etc'}")
    monkeypatch.setattr(dock, "_dbus_call", panel.dbus)
    monkeypatch.setattr(dock, "_running", lambda _program: panel.runs)
    monkeypatch.setattr(dock, "_wait", lambda condition, _seconds: condition())
    monkeypatch.setattr(dock, "_signal", panel.signal)
    monkeypatch.setattr(dock, "_start", panel.start)
    with monkeypatch.context() as patch:
        patch.setattr(dock.paths, "write_file", write_file)
        dock._lxqt(True)
    assert panel.log == steps and panel.runs
    text = file.read_text()
    assert pinned_apps(text) == [{"desktop": str(home / "data/applications/vaani.desktop")}]
    assert ("opacity=80" in text) is not hangs  # what the panel itself saved when it quit
    dock._lxqt(True)  # nothing to change: the panel is left alone
    assert panel.log == steps
