# Desktop Support

Two things depend on your desktop: how the **keyboard shortcut** is set up, and how Vaani
**types** into other apps.

## Keyboard shortcut

Wayland does not let apps grab global hotkeys. Instead, the desktop's own shortcut runs
`vaani toggle`, which tells the running app to start or stop over a local socket.

### GNOME, Ubuntu, Budgie, Pantheon, Unity

Vaani sets the shortcut itself: a custom shortcut named **Vaani voice typing** that runs
`vaani toggle`. The default is **Ctrl + Super + H**.

To change it, use **Settings → General → Keyboard shortcut → Apply shortcut**, or:

```bash
vaani shortcut --binding '<Control><Super>v'     # --force to take keys used elsewhere
vaani shortcut --remove
```

Vaani refuses keys that another shortcut of the desktop already uses, and names that shortcut,
unless you add `--force`.

### Other desktops

Add a custom shortcut once by hand. It must run `vaani toggle`. If `~/.local/bin` is not on
your `PATH`, use the full command that `vaani shortcut` prints.

| Desktop | Where |
|---|---|
| KDE Plasma 6 (Kubuntu) | System Settings → Keyboard → Shortcuts → Add New → Command or Script… |
| KDE Plasma 5 | System Settings → Shortcuts → Custom Shortcuts → Edit → New → Global Shortcut → Command/URL |
| Xfce (Xubuntu) | Settings → Keyboard → Application Shortcuts → + Add |
| MATE (Ubuntu MATE) | Control Center → Keyboard Shortcuts → Add |
| Cinnamon (Linux Mint) | System Settings → Keyboard → Shortcuts → Add custom shortcut |
| LXQt (Lubuntu) | Preferences → LXQt Settings → Shortcut Keys → Add |
| Sway, i3, Hyprland… | A key binding in your config that runs `vaani toggle` |

## Dock, taskbar or panel

The first install pins Vaani next to the apps you already have there. If you unpin it, an
upgrade does not pin it again.

```bash
vaani dock             # pin
vaani dock --remove    # unpin
```

| Desktop | Where |
|---|---|
| GNOME, Ubuntu | Dock |
| KDE Plasma | Task manager |
| Xfce, MATE | A launcher on the panel, next to the other launchers |
| Cinnamon | Grouped window list |
| LXQt | Quick launch |
| Budgie | Icon task list |

On Xfce, LXQt and Budgie the panel restarts for a moment to show the icon.

On other desktops (such as tiling window managers), or with a custom panel, pin it by hand
from the app menu.

## Typing methods

| Method | Works on | Needs | Notes |
|---|---|---|---|
| `portal` | GNOME and KDE (Wayland, and X11 when the portal supports it) | Nothing extra | The desktop asks once for “Remote desktop” permission. Vaani remembers the answer in `~/.local/share/vaani/portal_restore_token` (not on Ubuntu 22.04, whose portal cannot remember it) |
| `ydotool` | Any desktop | `ydotool` and its `ydotoold` service running, with access to `/dev/uinput` | Not installed by Vaani's scripts, because it needs a root service. See the [ydotool project](https://github.com/ReimuNotMoe/ydotool) |
| `wtype` | wlroots compositors (Sway, Hyprland…) and KDE on Wayland | `wtype` | Not used on GNOME, which does not support it |
| `xdotool` | X11 sessions | `xdotool` | Types any Unicode text on X11 |
| `clipboard` | Everywhere | A clipboard tool (`wl-clipboard` on Wayland, `xclip` or `xsel` on X11) or the Vaani UI | Copies each phrase and shows a notification; you paste it yourself |

**Automatic** (the default) picks the first method that is available:

- **Wayland:** ydotool (only if `ydotoold` is running) → wtype (not on GNOME) → portal → xdotool;
- **X11:** xdotool → ydotool → portal;
- if none works: clipboard.

So on a standard Ubuntu desktop, Automatic uses the **portal**. **Settings → Typing** shows
what Automatic chose, and `vaani doctor` lists every method with ✔ or ✘.

### Hindi, emoji and accented letters

The portal and ydotool send key presses, and can only type characters that exist on your
keyboard layout. For other text (Hindi, emoji, accents) they **paste through the clipboard**
instead, then put your previous clipboard text back.

- On Wayland, install `wl-clipboard` for reliable clipboard access.
- Terminals usually paste with **Ctrl + Shift + V**. Set **Settings → Typing → Paste shortcut**
  to match.

### Apps that drop characters

Some apps (remote desktops, some Electron apps, games) lose keys that arrive too fast. Raise
**Settings → Typing → Delay between keys** from 4 ms to 10 or 20 ms.

## The tray icon and voice bar

- Ubuntu's GNOME shows tray icons through the AppIndicator extension, which is installed by
  default. On GNOME without that extension there is no tray, and Vaani keeps the voice bar
  visible instead.
- On Wayland, the voice bar can float above other windows without taking focus only
  through XWayland, which needs `libxcb-cursor0` and the related libraries from
  `install-system-deps.sh`. Without them, Vaani shows only the tray
  icon while you dictate. You can still open the bar from the tray.

## Tested systems

| System | Status |
|---|---|
| Ubuntu 26.04, GNOME on Wayland, PipeWire | ✔ Tested |
| Ubuntu 24.04, GNOME on Wayland, PipeWire | ✔ Tested |
| GNOME on X11 | ◐ Code path exists (portal or xdotool), not tested yet |
| Ubuntu 22.04 (PulseAudio, portal v1) | ◐ Code path exists, not tested yet |
| KDE Plasma, Xfce, MATE, Cinnamon, LXQt | ◐ Works with a manual shortcut; typing through the portal (KDE), wtype, xdotool or ydotool |

If you try Vaani on an untested system, please
[open an issue](https://github.com/RudraLabs-dev/vaani-stt/issues) with the output of
`vaani doctor`, even when everything works.
