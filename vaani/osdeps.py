"""The system packages Vaani needs from Ubuntu or Debian, and installing the missing ones.

This is the only list of them. `vaani install` uses it, and scripts/install.sh runs this file
with the Python of the system before Vaani is installed, so it may import only the standard library:

    python3 -m vaani.osdeps            say what is missing (exit code 1: Vaani cannot run without it)
    python3 -m vaani.osdeps --install  also install it
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from typing import NamedTuple


class Package(NamedTuple):
    name: str
    purpose: str
    libs: tuple[str, ...] = ()  # it is there if the system knows all these libraries…
    programs: tuple[str, ...] = ()  # …and all these programs are in PATH


_WINDOWS = "Vaani's windows"
_X11 = "windows on X11, floating voice bar on Wayland"
_WAYLAND = "windows on Wayland"

BASE = (
    Package("libegl1", _WINDOWS, ("libEGL.so.1",)),
    Package("libgl1", _WINDOWS, ("libGL.so.1",)),
    Package("libxkbcommon0", _WINDOWS, ("libxkbcommon.so.0",)),
    Package("libx11-6", _WINDOWS, ("libX11.so.6",)),
    Package("libfontconfig1", _WINDOWS, ("libfontconfig.so.1",)),
    Package("libfreetype6", _WINDOWS, ("libfreetype.so.6",)),
    Package("libdbus-1-3", _WINDOWS, ("libdbus-1.so.3",)),
    # Called libglib2.0-0t64 since Ubuntu 24.04 and Debian 13; apt finds it by this name too.
    Package("libglib2.0-0", _WINDOWS, ("libglib-2.0.so.0",)),
)
WAYLAND = (
    Package("libwayland-client0", _WAYLAND, ("libwayland-client.so.0",)),
    Package("libwayland-cursor0", _WAYLAND, ("libwayland-cursor.so.0",)),
)
X11 = (  # they only work as a complete set: Qt needs every one of them
    Package("libxcb-cursor0", _X11, ("libxcb-cursor.so.0",)),
    Package("libxcb-icccm4", _X11, ("libxcb-icccm.so.4",)),
    Package("libxcb-image0", _X11, ("libxcb-image.so.0",)),
    Package("libxcb-keysyms1", _X11, ("libxcb-keysyms.so.1",)),
    Package("libxcb-randr0", _X11, ("libxcb-randr.so.0",)),
    Package("libxcb-render-util0", _X11, ("libxcb-render-util.so.0",)),
    Package("libxcb-shape0", _X11, ("libxcb-shape.so.0",)),
    Package("libxcb-util1", _X11, ("libxcb-util.so.1",)),
    Package("libxcb-xkb1", _X11, ("libxcb-xkb.so.1",)),
    Package("libxkbcommon-x11-0", _X11, ("libxkbcommon-x11.so.0",)),
    Package("libx11-xcb1", _X11, ("libX11-xcb.so.1",)),
)
PULSE = Package("pulseaudio-utils", "microphone: recording, names, mute and volume", programs=("parec", "pactl"))
PORTAUDIO = Package("libportaudio2", "microphone: alternative recorder", ("libportaudio.so.2",))
TYPING = (
    Package("wl-clipboard", "typing Hindi, emoji and accented letters on Wayland", programs=("wl-copy", "wl-paste")),
    Package("xdotool", "typing on X11", programs=("xdotool",)),
)
PACKAGES = (*BASE, *WAYLAND, *X11, PULSE, PORTAUDIO, *TYPING)


def system_libraries() -> set[str]:
    """The 64-bit libraries this system knows. Empty if it cannot tell (no ldconfig)."""
    ldconfig = shutil.which("ldconfig") or "/sbin/ldconfig"  # not in the PATH of a Debian user
    try:
        out = subprocess.run([ldconfig, "-p"], capture_output=True, text=True, timeout=10, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return set()
    # Steam and Wine bring 32-bit copies, listed as "(libc6)": they are of no use to Vaani.
    return set(re.findall(r"^\s*(\S+) \(libc6,(?:x86-64|AArch64)", out, re.MULTILINE))


def _session() -> str:
    """"x11", "wayland", or "" if that is not known, for example over SSH."""
    name = os.environ.get("XDG_SESSION_TYPE", "").lower()
    if name in ("x11", "wayland"):
        return name
    # A desktop started with `startx` calls its session "tty", so then the display decides.
    if os.environ.get("WAYLAND_DISPLAY"):
        return "wayland"
    return "x11" if os.environ.get("DISPLAY", "").startswith(":") else ""


def missing() -> list[Package]:
    libs = system_libraries()
    return [p for p in PACKAGES
            if (libs and not libs.issuperset(p.libs)) or not all(map(shutil.which, p.programs))]


def required(packages: list[Package]) -> list[Package]:
    """Those of the missing packages without which Vaani cannot open or cannot record here."""
    needed = {*BASE, *{"x11": X11, "wayland": WAYLAND}.get(_session(), ())}
    if not shutil.which("pw-record") and PULSE in packages and PORTAUDIO in packages:
        needed.add(PULSE)  # any one recorder is enough
    return [p for p in packages if p in needed]


def _names(packages: list[Package]) -> str:
    return " ".join(p.name for p in packages)


def how_to_install(packages: list[Package]) -> str:
    if shutil.which("apt-get"):
        return f"sudo apt update && sudo apt install -y {_names(packages)}"
    return f"install with your package manager (Debian/Ubuntu names): {_names(packages)}"


def _apt_install(packages: list[Package]) -> None:
    # One command, so that sudo asks for the password once. A failing update (one broken extra
    # repository is enough) must not stop the installation. Ubuntu may be installing its own
    # updates in the background: wait for it.
    script = f"apt-get update; apt-get -o DPkg::Lock::Timeout=120 install -y --no-install-recommends {_names(packages)}"
    command = ["sh", "-c", script]
    if os.geteuid() != 0:
        print("Installing them now. sudo may ask for your password; Vaani does not see it.")
        command.insert(0, "sudo")
    sys.stdout.flush()
    try:
        subprocess.run(command, check=False)
    except KeyboardInterrupt:
        print()
    except OSError as exc:  # no sudo on this system
        print(f"Could not run {command[0]}: {exc.strerror}")


def _show(packages: list[Package]) -> None:
    for p in packages:
        print(f"  {p.name:20s} {p.purpose}")


def ensure(install: bool = True) -> bool:
    """Say which packages are missing and install them. False if Vaani cannot run without
    one that is still missing; without the others it runs, with fewer features."""
    packages = missing()
    if not packages:
        print("System packages: all there.")
        return True
    print("Missing system packages:")
    _show(packages)
    if install and shutil.which("apt-get"):
        _apt_install(packages)
        packages = missing()
        if not packages:
            print("System packages installed.")
            return True
        print("\nThese system packages are still missing:")
        _show(packages)
    needed = required(packages)
    print(f"Vaani cannot run here without: {_names(needed)}" if needed
          else "Vaani runs without them, but these features do not work.")
    print(f"To add them:\n  {how_to_install(packages)}")
    return not needed


if __name__ == "__main__":
    sys.exit(0 if ensure(install="--install" in sys.argv[1:]) else 1)
