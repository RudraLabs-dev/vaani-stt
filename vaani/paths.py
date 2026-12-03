"""XDG-compliant locations for config, data, models, logs and the IPC socket."""

from __future__ import annotations

import os
from pathlib import Path

_APP = "vaani"


def _xdg(var: str, fallback: str) -> Path:
    value = os.environ.get(var)
    return Path(value) if value else Path.home() / fallback


def config_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config") / _APP


def data_dir() -> Path:
    return _xdg("XDG_DATA_HOME", ".local/share") / _APP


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
