"""XDG-compliant locations for config, data, models, logs and the IPC socket,
and one safe way to write the files that must never be left half-written."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

_APP = "vaani"


def _xdg(var: str, fallback: str) -> Path:
    value = os.environ.get(var)
    return Path(value) if value else Path.home() / fallback


def config_home() -> Path:
    """Where every program of this user keeps its settings."""
    return _xdg("XDG_CONFIG_HOME", ".config")


def data_home() -> Path:
    """Where app launchers and icons of this user live."""
    return _xdg("XDG_DATA_HOME", ".local/share")


def config_dir() -> Path:
    return config_home() / _APP


def data_dir() -> Path:
    return data_home() / _APP


def state_dir() -> Path:
    return _xdg("XDG_STATE_HOME", ".local/state") / _APP


def models_dir() -> Path:
    return data_dir() / "models"


def voice_dir() -> Path:
    """Where the enrolled voice print and voice sample live."""
    return data_dir() / "voice"


def config_file() -> Path:
    return config_dir() / "settings.json"


def log_file() -> Path:
    return state_dir() / "vaani.log"


def socket_path() -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/vaani-{os.getuid()}"
    return Path(runtime) / "vaani.sock"


def ensure_dirs() -> None:
    for d in (config_dir(), data_dir(), state_dir(), models_dir(), voice_dir()):
        d.mkdir(parents=True, exist_ok=True)
    # The voice print is biometric data: keep it private.
    os.chmod(voice_dir(), 0o700)


def write_file(path: Path, data: str | bytes, private: bool = False) -> None:
    """Replace a file in one step: after a crash it is the old or the new one, never half of it.

    Only its owner can read a new file, from the first byte on. A file that is already
    there keeps its permissions, unless ``private`` closes it for everybody else."""
    path = path.resolve()  # it may be a link, e.g. into a dotfiles folder
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data.encode("utf-8") if isinstance(data, str) else data)
        if path.exists() and not private:
            shutil.copymode(path, name)
        os.replace(name, path)
    except BaseException:
        os.unlink(name)
        raise
