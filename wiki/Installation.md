# Installation

## Requirements

- Linux with a desktop session (GNOME, KDE Plasma, Xfce, MATE, Cinnamon, LXQt…).
- Python 3.10 or newer.
- PipeWire or PulseAudio for the microphone.
- x86-64. ARM64 should work but is not tested.
- About 150 MB of disk for the default models, 500 MB more on a fast computer (which gets the
  `small` Whisper model), and up to about 2 GB more if you pick a large Whisper model.

| System | Status |
|---|---|
| Ubuntu 24.04 and newer, GNOME on Wayland (the default) | ✔ Supported, tested on 24.04 and 26.04 |
| Ubuntu 24.04 and newer, GNOME on X11 (“Ubuntu on Xorg”) | ◐ Should work (typing through the portal or `xdotool`), not tested yet |
| Ubuntu 22.04, GNOME | ◐ Should work, not tested yet. Records with PulseAudio (`parec`). The typing permission dialog may appear each time Vaani starts, because the 22.04 portal cannot remember the choice |
| Kubuntu, Xubuntu, Ubuntu MATE, Linux Mint and other flavours | ◐ Works, but you add the keyboard shortcut yourself (Vaani prints the steps). On X11, install `xdotool` for typing |
| Fedora 45, GNOME on Wayland (the default) | ✔ Tested in a virtual machine. Fedora 44 should work, but was only tested without a desktop |
| Ubuntu 20.04 and older | ✘ Not supported: Python 3.8 is too old |
| Ubuntu Server, WSL, no desktop | ✘ Nothing to type into. Only `vaani transcribe file.wav` works |

More detail per desktop: [Desktop Support](Desktop-Support).

## Install with apt (Ubuntu)

```bash
sudo add-apt-repository ppa:rudralabs/stable    # once
sudo apt install vaani-stt
vaani install                                   # keyboard shortcut, and Vaani on the dock
```

The [PPA](https://launchpad.net/~rudralabs/+archive/ubuntu/stable) has every release for Ubuntu 22.04,
24.04 and 26.04 on x86-64. The system packages come along, new versions come with the updates of the system, and
the offline models are downloaded when Vaani starts for the first time.

Grammar correction with Claude is not in this package, because Ubuntu has no version of the
`anthropic` library that is new enough for it. Install Vaani with pipx if you want that.

## Install with dnf (Fedora)

```bash
sudo dnf copr enable rudralabs/stable    # once
sudo dnf install vaani-stt
vaani install                            # keyboard shortcut, and Vaani on the dock
```

The [COPR project](https://copr.fedorainfracloud.org/coprs/rudralabs/stable/) has the newest release for
Fedora 44 and 45 on x86-64. As with apt, the system packages come along, updates come with those of the
system, the offline models are downloaded when Vaani starts for the first time, and grammar correction
with Claude is not included.

`dnf copr enable` notes that the COPR is not an official part of Fedora: answer `y`. If it also asks about a
“vendor change”, press Enter. `dnf install` asks once whether to import the key that signs the packages.

GNOME on Fedora shows no app icons in the top bar, so Vaani has none there: use the shortcut, the dock or the
voice bar.

## Install with pipx

Every release is on [PyPI](https://pypi.org/project/vaani-stt/) as `vaani-stt`. The name
`vaani` belongs to an unrelated project there. The command is still `vaani`.

```bash
sudo apt install pipx && pipx ensurepath    # once; then open a new terminal
pipx install "vaani-stt[all]"
vaani install            # system packages, launcher, icon and keyboard shortcut; add --autostart to start at login
vaani download           # offline models, chosen for this computer
```

[pipx](https://pipx.pypa.io/) keeps Vaani in its own Python environment. Plain
`pip install` outside a virtual environment is refused on Ubuntu 24.04 and newer. `[all]` adds
the Claude grammar engine and the PortAudio microphone backend, as the installer from source does.

pip and pipx install only Python packages. The [system packages](#system-packages) that Vaani
also needs come from `vaani install`, so do not skip it. After an upgrade, `vaani doctor` says
if a new version needs another one.

The [Releases page](https://github.com/RudraLabs-dev/vaani-stt/releases) has the same wheel
(`.whl`) and source archive to download. Install that with
`pipx install ./vaani_stt-<version>-py3-none-any.whl`.

## Install from source

```bash
sudo apt install git              # once
git clone https://github.com/RudraLabs-dev/vaani-stt.git && cd vaani-stt
./scripts/install.sh              # add --autostart to start Vaani when you log in
```

Run it without `sudo`; it asks for your password if [system packages](#system-packages) are
missing. The installer:

1. adds those packages (Ubuntu and Debian);
2. creates a private Python environment in `~/.local/share/vaani/venv`
   (with [uv](https://docs.astral.sh/uv/) if it is installed, which can also fetch a newer Python;
   otherwise with the system `python3`);
3. links the `vaani` command into `~/.local/bin`;
4. adds an app launcher and icon, pins Vaani to the dock, taskbar or panel
   (first install only, see [Desktop Support](Desktop-Support#dock-taskbar-or-panel)), and sets
   the keyboard shortcut (automatic on GNOME and Budgie; on other desktops it prints the steps);
5. downloads the small offline models: speech detection, light noise suppression and the
   Whisper model `base`;
6. checks how fast this computer is (about 20 seconds), and downloads the better model `small`
   if it can run it well. See [Models](Models#automatic-choice). An upgrade keeps the model
   and all other settings you chose.

Before it changes anything, the installer checks that this system can run Vaani: the Linux
version, processor, Python 3.10+ and free disk space. If not, it says why and stops. To run only
the checks, use `./scripts/install.sh --check`; it also lists the missing system packages.
`curl` is not needed. On a machine without a microphone recorder,
`./scripts/install.sh --no-mic` installs Vaani for `vaani transcribe` only, without system packages.

If `~/.local/bin` is not on your `PATH` yet, log out and back in, or use the full path
`~/.local/bin/vaani`.

### System packages

`vaani install` and `install.sh` look for these packages, list the missing ones with what they
are for, and install them with `sudo apt-get`. sudo asks for your password only if something is
missing, and Vaani does not see it. Vaani does not look for them when it starts.

| Package | Why |
|---|---|
| `libegl1`, `libgl1`, `libxkbcommon0`, `libx11-6`, `libfontconfig1`, `libfreetype6`, `libdbus-1-3`, `libglib2.0-0` | Required by Vaani's windows. Ubuntu desktops have them |
| `libwayland-client0`, `libwayland-cursor0` | Required on Wayland. Ubuntu desktops have them |
| `libxcb-cursor0`, `libxcb-icccm4`, `libxcb-image0`, `libxcb-keysyms1`, `libxcb-randr0`, `libxcb-render-util0`, `libxcb-shape0`, `libxcb-util1`, `libxcb-xkb1`, `libxkbcommon-x11-0`, `libx11-xcb1` | Required on X11. On Wayland they let the voice bar float above windows without taking focus, and enable clipboard paste without `wl-clipboard`. They only work as a complete set |
| `pulseaudio-utils` | `parec` and `pactl`: the microphone on PulseAudio systems such as Ubuntu 22.04, and device names, mute and volume |
| `libportaudio2` | The alternative PortAudio microphone backend |
| `wl-clipboard` | Reliable clipboard on Wayland, used to type Hindi, emoji and accented letters |
| `xdotool` | Typing in X11 sessions |

If they cannot be installed (no permission to use `sudo`, wrong password, no internet), Vaani
still adds the launcher and the shortcut, and prints the command to run later. `vaani install`
ends with an error only if Vaani cannot run without what is missing. On distributions without
`apt` it prints the names: install the packages that provide the same libraries and programs.

To install all of them yourself:

```bash
sudo apt install libegl1 libgl1 libxkbcommon0 libx11-6 libfontconfig1 libfreetype6 libdbus-1-3 \
    libglib2.0-0 libwayland-client0 libwayland-cursor0 libxcb-cursor0 libxcb-icccm4 libxcb-image0 \
    libxcb-keysyms1 libxcb-randr0 libxcb-render-util0 libxcb-shape0 libxcb-util1 libxcb-xkb1 \
    libxkbcommon-x11-0 libx11-xcb1 pulseaudio-utils libportaudio2 wl-clipboard xdotool
```

`ydotool` is not installed, because it needs a root service and access to
`/dev/uinput`. See [Desktop Support](Desktop-Support#typing-methods).

### Check the installation

```bash
vaani doctor          # add --mic for a 3-second microphone test
```

It lists the microphone backends, typing methods, models, online keys and file locations,
with ✔ or ✘ for each.

## Upgrade

With apt and dnf, Vaani is updated together with the system.

With pipx:

```bash
pipx upgrade vaani-stt
```

From source:

```bash
cd vaani-stt && git pull && ./scripts/install.sh
```

The installer upgrades the existing environment in place. All of these keep your settings, models
and voice print.

Restart Vaani after upgrading: `vaani quit`, then `vaani`.

## Uninstall

Installed from source:

```bash
./scripts/uninstall.sh            # keeps settings, models and your voice print
./scripts/uninstall.sh --purge    # deletes everything, including the voice print
```

The uninstaller quits Vaani, removes the keyboard shortcut, the icon on the dock, taskbar or
panel, the command, the launcher, the icon, autostart and the Python environment, and forgets
the typing permission. A shortcut that you added by hand stays: remove it in your desktop's settings.
The [system packages](#system-packages) stay too, because other programs may use them.

Installed with apt, dnf or pipx:

```bash
vaani quit; vaani shortcut --remove; vaani dock --remove
sudo apt remove vaani-stt         # installed with apt
sudo dnf remove vaani-stt         # installed with dnf
pipx uninstall vaani-stt          # installed with pipx
rm -f ~/.local/share/applications/vaani.desktop ~/.config/autostart/vaani.desktop \
      ~/.local/share/icons/hicolor/scalable/apps/vaani.svg
```

This keeps your settings, models and voice print. To delete them too:
`rm -rf ~/.config/vaani ~/.local/share/vaani ~/.local/state/vaani`.
