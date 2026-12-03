"""Tiny line-based Unix-socket protocol between the running app and the CLI.

Wayland does not let applications grab global hotkeys, so the keyboard
shortcut runs ``vaani toggle``, which sends "toggle" over this socket.
"""

from __future__ import annotations

import logging
import os
import socket
import threading
from typing import Callable

from . import paths

log = logging.getLogger(__name__)

Handler = Callable[[str], str]


class AlreadyRunning(RuntimeError):
    pass


class IPCServer:
    def __init__(self, handler: Handler) -> None:
        self.handler = handler
        self.path = paths.socket_path()
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            if is_running():
                raise AlreadyRunning(f"Vaani is already running ({self.path})")
            self.path.unlink()  # stale socket from a crash
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.bind(str(self.path))
        os.chmod(self.path, 0o600)
        sock.listen(8)
        self._sock = sock
        self._thread = threading.Thread(target=self._serve, name="ipc", daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        sock = self._sock  # local reference: stop() may clear the attribute meanwhile
        assert sock is not None
        while True:
            try:
                conn, _ = sock.accept()
            except OSError:
                return
            with conn:
                try:
                    conn.settimeout(3)
                    data = conn.recv(4096).decode("utf-8", errors="replace").strip()
                    reply = self.handler(data) if data else "error: empty command"
                except Exception as exc:  # report, don't crash the server
                    log.exception("IPC command failed")
                    reply = f"error: {exc}"
                try:
                    conn.sendall((reply + "\n").encode("utf-8"))
                except OSError:
                    pass

    def stop(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            finally:
                self._sock = None
                try:
                    self.path.unlink()
                except OSError:
                    pass


def send(command: str, timeout: float = 5.0) -> str:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(str(paths.socket_path()))
        s.sendall((command + "\n").encode("utf-8"))
        chunks = []
        while True:
            data = s.recv(4096)
            if not data:
                break
            chunks.append(data)
            if data.endswith(b"\n"):
                break
        return b"".join(chunks).decode("utf-8", errors="replace").strip()


def is_running() -> bool:
    try:
        return send("ping", timeout=1.0) == "pong"
    except OSError:
        return False
