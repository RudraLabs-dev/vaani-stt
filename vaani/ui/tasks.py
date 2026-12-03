"""Run slow work off the UI thread and deliver the result back on it."""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, Signal, Slot

log = logging.getLogger(__name__)
_pending: set["_Relay"] = set()

Callback = Callable[[Any, Optional[BaseException]], None]


class _Relay(QObject):
    done = Signal(object, object)

    def __init__(self, callback: Callback) -> None:
        super().__init__()
        self._callback = callback
        self.done.connect(self._deliver)  # receiver lives in the UI thread → queued call

    @Slot(object, object)
    def _deliver(self, result: Any, error: Optional[BaseException]) -> None:
        try:
            self._callback(result, error)
        finally:
            _pending.discard(self)


def run_async(fn: Callable[[], Any], callback: Callback) -> None:
    relay = _Relay(callback)
    _pending.add(relay)

    def work() -> None:
        try:
            result, error = fn(), None
        except BaseException as exc:  # delivered to the callback, not lost
            log.debug("Background task failed", exc_info=True)
            result, error = None, exc
        relay.done.emit(result, error)

    threading.Thread(target=work, daemon=True).start()
