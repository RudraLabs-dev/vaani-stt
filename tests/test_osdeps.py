"""vaani/osdeps.py: which system packages are missing, and installing them. The system is a fake
here; .github/scripts/fresh_install.sh does it for real, on a new Ubuntu."""

import argparse
import subprocess
from pathlib import Path

import pytest

from vaani import cli, desktop, dock, osdeps

LIBS = {lib for p in osdeps.PACKAGES for lib in p.libs}
PROGRAMS = {"apt-get", "sudo", "pw-record", *(prog for p in osdeps.PACKAGES for prog in p.programs)}


@pytest.fixture
def system(monkeypatch):
    """A Wayland desktop with everything; the tests take things away. ran: what was run."""
    class System:
        libs, programs, ran = set(LIBS), set(PROGRAMS), []
        apt_works, uid = True, 1000

    sys_ = System()
    sys_.libs, sys_.programs, sys_.ran = set(LIBS), set(PROGRAMS), []

    def run(command, **_kwargs):
        if "sudo" in command and "sudo" not in sys_.programs:
            raise FileNotFoundError(2, "No such file or directory")
        sys_.ran.append(command)
        if sys_.apt_works:
            sys_.libs, sys_.programs = set(LIBS), sys_.programs | PROGRAMS
        return subprocess.CompletedProcess(command, 0 if sys_.apt_works else 100)

    monkeypatch.setattr(osdeps, "system_libraries", lambda: sys_.libs)
    monkeypatch.setattr(osdeps.shutil, "which", lambda name: f"/usr/bin/{name}" if name in sys_.programs else None)
    monkeypatch.setattr(osdeps.subprocess, "run", run)
    monkeypatch.setattr(osdeps.os, "geteuid", lambda: sys_.uid)
    for name in ("DISPLAY", "WAYLAND_DISPLAY", "SUDO_USER"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    return sys_


def names(packages):
    return [p.name for p in packages]


def test_every_package_can_be_found_missing():
    assert len(set(names(osdeps.PACKAGES))) == len(osdeps.PACKAGES)
    assert all(p.libs or p.programs for p in osdeps.PACKAGES)


def test_no_password_when_nothing_is_missing(system):
    assert osdeps.ensure() and not system.ran


def test_installs_all_that_is_missing_with_one_password(system, capsys):
    system.libs -= {"libxcb-cursor.so.0", "libportaudio.so.2"}
    system.programs -= {"wl-copy", "wl-paste", "pactl"}
    assert osdeps.ensure()
    [command] = system.ran
    assert command[:3] == ["sudo", "sh", "-c"]
    packages = command[3].split(" install -y --no-install-recommends ")[1]
    assert packages == "libxcb-cursor0 pulseaudio-utils libportaudio2 wl-clipboard"
    assert "typing Hindi" in capsys.readouterr().out  # what each one is for


def test_root_needs_no_sudo(system):
    system.uid = 0
    system.libs.clear()
    system.libs.add("libc.so.6")
    system.programs.remove("sudo")
    assert osdeps.ensure() and system.ran[0][0] == "sh"


@pytest.mark.parametrize("sudo", [True, False])
@pytest.mark.parametrize("lib, can_run", [("libEGL.so.1", False), ("libxcb-cursor.so.0", True)])
def test_when_it_cannot_install_it_says_what_to_do(system, capsys, lib, can_run, sudo):
    """Wrong password, no internet, not allowed to use sudo, or no sudo at all."""
    system.apt_works = False
    system.libs.remove(lib)
    if not sudo:
        system.programs.remove("sudo")
    assert osdeps.ensure() == can_run
    out = capsys.readouterr().out
    package = {"libEGL.so.1": "libegl1"}.get(lib, "libxcb-cursor0")
    assert f"sudo apt update && sudo apt install -y {package}\n" in out
    assert (f"cannot run here without: {package}" in out) != can_run


def test_ctrl_c_at_the_password_is_a_no(system, monkeypatch):
    def interrupted(*_args, **_kwargs):
        raise KeyboardInterrupt

    system.programs.remove("xdotool")
    monkeypatch.setattr(osdeps.subprocess, "run", interrupted)
    assert osdeps.ensure()


def test_other_distributions_get_the_names(system, capsys):
    system.programs -= {"apt-get", "xdotool"}
    assert osdeps.ensure() and not system.ran
    assert "with your package manager (Debian/Ubuntu names): xdotool" in capsys.readouterr().out


@pytest.mark.parametrize("env, needed", [
    ({"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"}, True),
    ({"XDG_SESSION_TYPE": "tty", "DISPLAY": ":0"}, True),  # a desktop started with `startx`
    ({"XDG_SESSION_TYPE": "", "DISPLAY": ":0"}, True),
    ({"XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}, False),
    ({"XDG_SESSION_TYPE": "tty"}, False),  # SSH: which desktop will be used is not known
    ({"XDG_SESSION_TYPE": "tty", "DISPLAY": "localhost:10.0"}, False),  # SSH with X forwarding
])
def test_x11_libraries_are_required_only_on_x11(system, monkeypatch, env, needed):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    system.libs.remove("libxcb-cursor.so.0")
    assert names(osdeps.missing()) == ["libxcb-cursor0"]
    assert bool(osdeps.required(osdeps.missing())) == needed


@pytest.mark.parametrize("recorder", ["pw-record", "parec", "libportaudio.so.2", None])
def test_one_recorder_is_enough(system, recorder):
    system.programs -= {"pw-record", "parec", "pactl"} - {recorder}
    system.libs -= {"libportaudio.so.2"} - {recorder}
    if recorder == "parec":
        system.programs.add("pactl")  # the same package
    assert names(osdeps.required(osdeps.missing())) == ([] if recorder else ["pulseaudio-utils"])


def test_libraries_are_not_guessed_without_ldconfig(system):
    system.libs.clear()
    assert osdeps.missing() == []


def test_32_bit_libraries_do_not_count(monkeypatch):
    listing = ("2 libs found in cache\n\tlibEGL.so.1 (libc6) => /lib/i386-linux-gnu/libEGL.so.1\n"
               "\tlibGL.so.1 (libc6,x86-64) => /lib/x86_64-linux-gnu/libGL.so.1\n"
               "\tlibX11.so.6 (libc6,AArch64) => /lib/aarch64-linux-gnu/libX11.so.6\n")
    monkeypatch.setattr(osdeps.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=listing))
    assert osdeps.system_libraries() == {"libGL.so.1", "libX11.so.6"}


@pytest.fixture
def install(system, monkeypatch, tmp_path):
    """`vaani install` without touching this desktop. Returns (exit code, was the launcher added)."""
    added = []
    monkeypatch.setattr(desktop, "install_launcher", lambda: added.append(1) or tmp_path)
    monkeypatch.setattr(desktop, "registered_shortcut", lambda: "<Super>h")
    monkeypatch.setattr(dock, "available", lambda: False)

    def run(**options):
        code = cli.cmd_install(argparse.Namespace(**{"autostart": False, "no_system_packages": False, **options}))
        return code, bool(added)

    return run


def test_vaani_install_adds_the_packages(system, install):
    system.libs.remove("libEGL.so.1")
    assert install() == (0, True) and len(system.ran) == 1


def test_vaani_install_goes_on_without_a_required_package_but_fails(system, install):
    system.apt_works = False
    system.libs.remove("libEGL.so.1")
    assert install() == (1, True)


def test_vaani_install_can_leave_the_packages_alone(system, install):
    system.libs.remove("libEGL.so.1")
    assert install(no_system_packages=True) == (0, True) and not system.ran


def test_vaani_install_refuses_sudo(system, install, monkeypatch):
    system.uid = 0
    monkeypatch.setenv("SUDO_USER", "me")
    assert install() == (1, False) and not system.ran


@pytest.mark.parametrize("page", ["README.md", "wiki/Installation.md"])
def test_the_documented_command_has_every_package(page):
    text = (Path(__file__).resolve().parent.parent / page).read_text(encoding="utf-8")
    command = text.split("sudo apt install libegl1", 1)[1].split("```", 1)[0].replace("\\", " ")
    assert ["libegl1", *command.split()] == names(osdeps.PACKAGES)
