# Files and Folders

Vaani follows the XDG base directory rules. If you set `XDG_CONFIG_HOME`, `XDG_DATA_HOME`,
`XDG_STATE_HOME` or `XDG_RUNTIME_DIR`, those folders are used instead of the defaults below.

| What | Where | Notes |
|---|---|---|
| Settings | `~/.config/vaani/settings.json` | Readable only by you. Can hold API keys. See [Settings](Settings) |
| Models | `~/.local/share/vaani/models/` | ONNX models, and Whisper in `whisper/`. See [Models](Models) |
| Speed of this computer | `~/.local/share/vaani/speed.json` | Measured once, for the automatic choice of model and CPU threads. See [Models](Models#automatic-choice) |
| Voice print and voice sample | `~/.local/share/vaani/voice/` | Folder readable only by you. See [Only My Voice](Only-My-Voice) |
| Typing permission | `~/.local/share/vaani/portal_restore_token` | Lets the portal remember your “Remote desktop” answer |
| Dock marker | `~/.local/share/vaani/dock_pinned` | The desktops on which Vaani was pinned or unpinned once, so that an upgrade does not pin it again |
| Python environment | `~/.local/share/vaani/venv/` | Created by `scripts/install.sh`. pipx keeps its own, see `pipx environment` |
| Log | `~/.local/state/vaani/vaani.log` | Rotates at 1 MB, keeping two old files |
| Control socket | `$XDG_RUNTIME_DIR/vaani.sock` (else `/tmp/vaani-<uid>/vaani.sock`) | Used by `vaani toggle` and the other control commands |
| Command | `~/.local/bin/vaani` | A link into the Python environment |
| App launcher | `~/.local/share/applications/vaani.desktop` | |
| Icon | `~/.local/share/icons/hicolor/scalable/apps/vaani.svg` | |
| Start at login | `~/.config/autostart/vaani.desktop` | Only when *Start Vaani when I log in* is on |
| Keyboard shortcut (GNOME) | dconf: `/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/vaani/` | Remove it with `vaani shortcut --remove` |
| Keyboard shortcut (Budgie 10.10 and newer) | dconf: `/org/buddiesofbudgie/settings-daemon/plugins/media-keys/custom-keybindings/custom-vaani/` | The same |

## Common resets

| To… | Do this |
|---|---|
| Go back to default settings | `vaani quit`, delete `~/.config/vaani/settings.json`, start Vaani |
| Be asked for the typing permission again | Delete `~/.local/share/vaani/portal_restore_token` |
| Delete your voice data | Settings → My voice → **Delete my voice data** |
| Free disk space | Delete unused Whisper sizes in `~/.local/share/vaani/models/whisper` |
| Remove everything | `./scripts/uninstall.sh --purge`, or with pipx see [Uninstall](Installation#uninstall) |

## Backing up

To move Vaani to a new computer, copy `~/.config/vaani` (settings) and, if you want,
`~/.local/share/vaani/voice` (voice print) and `~/.local/share/vaani/models` (saves the
downloads). Install Vaani on the new computer first.
