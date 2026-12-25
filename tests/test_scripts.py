"""scripts/install.sh (its check before the installation) and scripts/uninstall.sh.

They run in an empty home directory, and the system tools they ask are replaced by fakes.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
pytestmark = pytest.mark.skipif(not shutil.which("bash") or os.name != "posix", reason="needs bash")

QT = ("libEGL.so.1 libGL.so.1 libxkbcommon.so.0 libX11.so.6 libfontconfig.so.1 libfreetype.so.6 libdbus-1.so.3 "
      "libglib-2.0.so.0").split()
WAYLAND = "libwayland-client.so.0 libwayland-cursor.so.0".split()
XCB = ("libxcb-cursor.so.0 libxcb-icccm.so.4 libxcb-image.so.0 libxcb-keysyms.so.1 libxcb-randr.so.0 "
       "libxcb-render-util.so.0 libxcb-shape.so.0 libxcb-util.so.1 libxcb-xkb.so.1 libxkbcommon-x11.so.0 "
       "libX11-xcb.so.1").split()


@pytest.fixture
def run(tmp_path):
    """Runs a script. tools: {program: shell code} goes before the real programs of this system."""
    home, tools_dir = tmp_path / "home", tmp_path / "tools"
    home.mkdir()
    tools_dir.mkdir()

    def script(name, *args, tools=None, **env):
        for tool, code in (tools or {}).items():
            file = tools_dir / tool
            file.write_text(f"#!/bin/sh\n{code}\n")
            file.chmod(0o755)
        return subprocess.run(["bash", str(SCRIPTS / name), *args], capture_output=True, text=True, timeout=60,
                              check=False, env={"HOME": str(home), "PATH": f"{tools_dir}:/usr/bin:/bin", **env})

    script.home = home
    return script


def system(libs=(*QT, *WAYLAND, *XCB), machine="x86_64", python="exit 0", free=5000):
    """A computer as the check sees it; by default one on which nothing is missing."""
    listing = "\n".join(f"\t{lib} (libc6,x86-64) => /lib/{lib}" for lib in libs)
    return {
        "uname": f'[ "$1" = -m ] && echo {machine} || echo Linux',
        "ldconfig": f"cat <<'EOF'\n{listing}\nEOF",
        "python3": f'[ "$1" = -V ] && echo "Python 3.12.3" && exit 0\n{python}',
        "pw-record": "exit 0",
        "dpkg": "exit 1",  # "is this Ubuntu older than 22.04?" no
        "df": f"echo header; echo '/dev/sda1 1 1 {free} 1% /'",
        "apt-get": "exit 1",
    }


@pytest.fixture
def check(run):
    def run_check(tools, **env):
        done = run("install.sh", "--check", tools=tools, **env)
        assert not list(run.home.iterdir())  # the check never changes anything
        return done

    return run_check


@pytest.mark.parametrize("session", [
    {"XDG_SESSION_TYPE": "x11"}, {"XDG_SESSION_TYPE": "wayland"}, {}, {"XDG_SESSION_TYPE": "tty", "DISPLAY": ":0"}])
def test_check_passes_when_nothing_is_missing(check, session):
    done = check(system(), **session)
    assert done.returncode == 0, done.stderr + done.stdout
    assert "This system can run Vaani." in done.stdout and "✘" not in done.stdout


@pytest.mark.parametrize("session, needed", [
    ({"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"}, True),
    ({"XDG_SESSION_TYPE": "tty", "DISPLAY": ":0"}, True),  # a desktop started with `startx`
    ({"DISPLAY": ":0"}, True),
    ({"XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}, False),
    ({"XDG_SESSION_TYPE": "tty"}, False),  # SSH: which desktop will be used is not known
    ({"XDG_SESSION_TYPE": "tty", "DISPLAY": "localhost:10.0"}, False),  # SSH with X forwarding
])
def test_x11_needs_its_libraries_only_on_x11(check, session, needed):
    done = check(system(libs=(*QT, *WAYLAND, *XCB[1:])), **session)
    assert (done.returncode != 0) == needed
    assert ("sudo apt update && sudo apt install -y libxcb-cursor0\n" in done.stderr) == needed


@pytest.mark.parametrize("changed, reason", [
    ({"machine": "i686"}, "64-bit"),
    ({"free": 900}, "1.5 GB"),
    ({"python": "exit 1"}, "Python 3.10 or newer"),
    ({"libs": (*WAYLAND, *XCB)}, "libegl1"),
])
def test_check_says_why_it_stops(check, changed, reason):
    done = check(system(**changed), XDG_SESSION_TYPE="wayland")
    assert done.returncode == 1 and reason in done.stdout + done.stderr
    assert "Nothing was installed" in done.stderr


def test_install_refuses_an_unknown_option(run):
    done = run("install.sh", "--chek")
    assert done.returncode == 1 and "--chek" in done.stderr and not list(run.home.iterdir())


@pytest.fixture
def installed(run):
    """Files of an installation, with a `vaani` command that writes down how it was called."""
    share, conf = run.home / ".local/share", run.home / ".config"
    for file in (share / "vaani/venv/bin/python", share / "vaani/models/vad.onnx", share / "vaani/dock_pinned",
                 share / "applications/vaani.desktop", share / "applications/other.desktop",
                 share / "icons/hicolor/scalable/apps/vaani.svg", conf / "autostart/vaani.desktop",
                 conf / "vaani/settings.json", run.home / ".local/state/vaani/vaani.log"):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("x")
    command = run.home / ".local/bin/vaani"
    command.parent.mkdir(parents=True)
    command.write_text('#!/bin/sh\necho "$*" >>"$HOME/calls"\n')
    command.chmod(0o755)
    return run


def files(run):
    return {str(f.relative_to(run.home)) for f in run.home.rglob("*") if f.is_file()} - {"calls"}


def test_uninstall_keeps_settings_and_models(installed):
    done = installed("uninstall.sh")  # ~/.local/bin is not in PATH here
    assert done.returncode == 0, done.stderr
    assert (installed.home / "calls").read_text().splitlines() == ["quit", "shortcut --remove", "dock --remove"]
    assert files(installed) == {".local/share/vaani/models/vad.onnx", ".local/share/applications/other.desktop",
                                ".config/vaani/settings.json", ".local/state/vaani/vaani.log"}


def test_purge_deletes_everything_of_vaani(installed):
    assert installed("uninstall.sh", "--purge").returncode == 0
    assert files(installed) == {".local/share/applications/other.desktop"}


def test_uninstall_refuses_an_unknown_option_before_it_removes_anything(installed):
    before = files(installed)
    done = installed("uninstall.sh", "--purg")
    assert done.returncode == 1 and "Nothing was removed" in done.stderr
    assert files(installed) == before and not (installed.home / "calls").exists()
