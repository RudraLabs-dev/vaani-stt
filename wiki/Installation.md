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
| Ubuntu 20.04 and older | ✘ Not supported: Python 3.8 is too old |
| Ubuntu Server, WSL, no desktop | ✘ Nothing to type into. Only `vaani transcribe file.wav` works |

More detail per desktop: [Desktop Support](Desktop-Support).

## Install with pipx

Every release is on [PyPI](https://pypi.org/project/vaani-stt/) as `vaani-stt`. The name
`vaani` belongs to an unrelated project there. The command is still `vaani`.

```bash
sudo apt install pipx && pipx ensurepath    # once; then open a new terminal
pipx install "vaani-stt[all]"
vaani install            # launcher, icon and keyboard shortcut; add --autostart to start at login
vaani download           # offline models, chosen for this computer
```

[pipx](https://pipx.pypa.io/) keeps Vaani in its own Python environment. Plain
`pip install` outside a virtual environment is refused on Ubuntu 24.04 and newer. `[all]` adds
the Claude grammar engine and the PortAudio microphone backend, as the installer from source does.

pipx does not check this system first. If Vaani does not start or cannot hear you, install the
[recommended system packages](#recommended-system-packages) and run `vaani doctor`.

The [Releases page](https://github.com/RudraLabs-dev/vaani-stt/releases) has the same wheel
(`.whl`) and source archive to download. Install that with
`pipx install ./vaani_stt-<version>-py3-none-any.whl`.

## Install from source

```bash
git clone https://github.com/RudraLabs-dev/vaani-stt.git && cd vaani-stt
./scripts/install.sh              # add --autostart to start Vaani when you log in
```

No `sudo` is needed. The installer:

1. creates a private Python environment in `~/.local/share/vaani/venv`
   (with [uv](https://docs.astral.sh/uv/) if it is installed, which can also fetch a newer Python;
   otherwise with the system `python3`);
2. links the `vaani` command into `~/.local/bin`;
3. adds an app launcher and icon, pins Vaani to the dock, taskbar or panel
   (first install only, see [Desktop Support](Desktop-Support#dock-taskbar-or-panel)), and sets
   the keyboard shortcut (automatic on GNOME and Budgie; on other desktops it prints the steps);
4. downloads the small offline models: speech detection, light noise suppression and the
   Whisper model `base`;
5. checks how fast this computer is (about 20 seconds), and downloads the better model `small`
   if it can run it well. See [Models](Models#automatic-choice). An upgrade keeps the model
   and all other settings you chose.

Before it changes anything, the installer checks that this system can run Vaani: the Linux
version, processor, Python 3.10+, a microphone recorder, the libraries the windows need, and
free disk space. If something is missing it lists everything at once, prints the command that
installs it, and stops without installing. To run only this check, use
`./scripts/install.sh --check`. Missing optional packages never stop it: it lists them at the
end with what each one is for.
`python3-venv` and `curl` are not needed. On a machine without a microphone recorder,
`./scripts/install.sh --no-mic` installs Vaani for `vaani transcribe` only.

If `~/.local/bin` is not on your `PATH` yet, log out and back in, or use the full path
`~/.local/bin/vaani`.

### Recommended system packages

```bash
./scripts/install-system-deps.sh
```

Without the source folder, install the same packages directly:

```bash
sudo apt install libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 \
    libxcb-render-util0 libxcb-shape0 libxcb-util1 libxcb-xkb1 libxkbcommon-x11-0 libx11-xcb1 \
    wl-clipboard libportaudio2 xdotool pulseaudio-utils
```

The script asks before it runs `sudo apt-get install`. The packages are for:

| Package | Why |
|---|---|
| `libxcb-cursor0` and the other `libxcb-*` / `libxkbcommon-x11-0` libraries in the script | They only work as a complete set. On X11 Vaani needs them to open; on Wayland they let the voice bar float above windows without taking focus, and enables clipboard paste without `wl-clipboard`. |
| `wl-clipboard` | Reliable clipboard on Wayland, used to type Hindi, emoji and accented letters |
| `libportaudio2` | The alternative PortAudio microphone backend |
| `xdotool` | Typing in X11 sessions |
| `pulseaudio-utils` | `parec` and `pactl`: the microphone on PulseAudio systems such as Ubuntu 22.04, and device names. Usually already installed |

`ydotool` is not installed by this script, because it needs a root service and access to
`/dev/uinput`. See [Desktop Support](Desktop-Support#typing-methods).

### Check the installation

```bash
vaani doctor          # add --mic for a 3-second microphone test
```

It lists the microphone backends, typing methods, models, online keys and file locations,
with ✔ or ✘ for each.

## Upgrade

With pipx:

```bash
pipx upgrade vaani-stt
```

From source:

```bash
cd vaani-stt && git pull && ./scripts/install.sh
```

The installer upgrades the existing environment in place. Both ways keep your settings, models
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

Installed with pipx:

```bash
vaani quit; vaani shortcut --remove; vaani dock --remove
pipx uninstall vaani-stt
rm -f ~/.local/share/applications/vaani.desktop ~/.config/autostart/vaani.desktop \
      ~/.local/share/icons/hicolor/scalable/apps/vaani.svg
```

This keeps your settings, models and voice print. To delete them too:
`rm -rf ~/.config/vaani ~/.local/share/vaani ~/.local/state/vaani`.
