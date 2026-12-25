"""Qt application: tray icon, voice bar, settings, notifications and IPC wiring."""

from __future__ import annotations

import ctypes.util
import json
import logging
import os
import signal
import sys
import threading
from typing import Any, Optional

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtGui import QAction, QActionGroup, QGuiApplication
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from .. import APP_NAME, __version__, config, desktop, ipc, paths, speaker, typer
from ..config import Settings
from ..engine import Engine, EngineEvents, State
from .enroll_dialog import EnrollDialog
from .icons import app_icon, state_icon
from .overlay import VoiceBar
from .settings_dialog import SettingsDialog

log = logging.getLogger(__name__)


def _choose_platform() -> None:
    """Prefer XWayland when possible: the voice bar can then float above other
    windows without stealing focus, and the clipboard works while unfocused.

    Qt tries the platforms in order. The xcb plugin needs several system libraries
    besides xcb-cursor, and Qt aborts the whole process when the only platform it
    may use does not load, so Wayland stays in the list as the fallback."""
    if os.environ.get("QT_QPA_PLATFORM"):
        return
    if os.environ.get("WAYLAND_DISPLAY") and os.environ.get("DISPLAY") and ctypes.util.find_library("xcb-cursor"):
        os.environ["QT_QPA_PLATFORM"] = "xcb;wayland"


class EngineBridge(QObject, EngineEvents):
    """Engine callbacks (any thread) → Qt signals (delivered on the UI thread)."""

    stateChanged = Signal(str)
    levelChanged = Signal(float, bool)
    busyChanged = Signal(bool)
    typed = Signal(str, object)
    noticed = Signal(str, str)

    def state_changed(self, state: State) -> None:
        self.stateChanged.emit(state.value)

    def level(self, db: float, speaking: bool) -> None:
        self.levelChanged.emit(db, speaking)

    def busy(self, busy: bool) -> None:
        self.busyChanged.emit(busy)

    def text_typed(self, text: str, info: dict) -> None:
        self.typed.emit(text, info)

    def notice(self, message: str, kind: str = "info") -> None:
        self.noticed.emit(message, kind)


class ClipboardBridge(QObject):
    """Lets the typing thread use the Qt clipboard (which must run on the UI thread)."""

    _set = Signal(str, object)
    _get = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self._set.connect(self._do_set)
        self._get.connect(self._do_get)

    @Slot(str, object)
    def _do_set(self, text: str, box: dict) -> None:
        QGuiApplication.clipboard().setText(text)
        box["ok"] = True
        box["event"].set()

    @Slot(object)
    def _do_get(self, box: dict) -> None:
        box["text"] = QGuiApplication.clipboard().text()
        box["event"].set()

    def set_text(self, text: str) -> bool:
        box: dict[str, Any] = {"event": threading.Event()}
        self._set.emit(text, box)
        return bool(box["event"].wait(2) and box.get("ok"))

    def get_text(self) -> Optional[str]:
        box: dict[str, Any] = {"event": threading.Event(), "text": None}
        self._get.emit(box)
        box["event"].wait(2)
        return box["text"]


class VaaniApp(QObject):
    remote = Signal(str, object)  # IPC command needing the UI thread

    def __init__(self, qapp: QApplication) -> None:
        super().__init__()
        self.qapp = qapp
        self.first_run = not paths.config_file().exists()
        self.settings: Settings = config.load()
        self.bridge = EngineBridge()
        self.engine = Engine(self.settings, self.bridge)
        self.state = "off"
        self.busy = False
        self._settings_dialog: Optional[SettingsDialog] = None
        self._enroll_dialog: Optional[EnrollDialog] = None
        self.server = ipc.IPCServer(self._ipc)
        self.floating_ok = QGuiApplication.platformName() == "xcb"

        if self.floating_ok:  # X11 clipboard works without focus; GNOME bridges it to Wayland apps
            self.clip = ClipboardBridge()
            typer.Clipboard.qt_setter = self.clip.set_text
            typer.Clipboard.qt_getter = self.clip.get_text
        typer.ClipboardTyper.notify = lambda msg: self.bridge.notice(msg, "info")

        self.bar = VoiceBar()
        self.bar.toggle_requested.connect(self.engine.toggle)
        self.bar.settings_requested.connect(self.open_settings)

        self.tray = QSystemTrayIcon(state_icon("off"), self)
        self.tray.setToolTip(APP_NAME)
        self.tray.activated.connect(self._tray_activated)
        self._build_menu()

        self.bridge.stateChanged.connect(self._on_state)
        self.bridge.levelChanged.connect(self.bar.set_level)
        self.bridge.busyChanged.connect(self._on_busy)
        self.bridge.typed.connect(self._on_typed)
        self.bridge.noticed.connect(self._on_notice)
        self.remote.connect(self._on_remote)
        self._apply_ui_settings()

    # ------------------------------------------------------------------
    def start(self) -> bool:
        try:
            self.server.start()
        except ipc.AlreadyRunning:
            ipc.send("settings")
            return False
        self.engine.start()
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
        else:
            self.settings.general.overlay = "always"  # no tray: the bar is the only UI
        self._update_bar_visibility()
        if self.first_run:
            config.save(self.settings)
            QTimer.singleShot(600, self._welcome)
        return True

    def shutdown(self) -> None:
        self.server.stop()
        self.engine.shutdown()
        self.tray.hide()

    # ------------------------------------------------------------------
    # Tray
    # ------------------------------------------------------------------
    def _build_menu(self) -> None:
        m = QMenu()
        self.act_toggle = m.addAction("Start voice typing", self.engine.toggle)
        m.addSeparator()
        self.act_wake = QAction("Listen for wake phrase", m, checkable=True)
        self.act_wake.toggled.connect(lambda on: self._quick_set("wake", "enabled", on))
        m.addAction(self.act_wake)
        self.act_voice = QAction("Only my voice", m, checkable=True)
        self.act_voice.toggled.connect(lambda on: self._quick_set("speaker", "verify", on))
        m.addAction(self.act_voice)
        mode_menu = m.addMenu("Mode")
        self.mode_group = QActionGroup(m)
        self.mode_actions = {}
        for value, label in config.MODES.items():
            a = QAction(label.split(" (")[0], mode_menu, checkable=True)
            a.triggered.connect(lambda _c=False, v=value: self._quick_set("general", "mode", v))
            self.mode_group.addAction(a)
            mode_menu.addAction(a)
            self.mode_actions[value] = a
        m.addSeparator()
        m.addAction("Show voice bar", self._show_bar)
        m.addAction("Settings…", self.open_settings)
        m.addAction("Register my voice…", self.open_enroll)
        m.addAction(f"About {APP_NAME}", self._about)
        m.addSeparator()
        m.addAction("Quit", self._quit_from_menu)
        self.menu = m
        self.tray.setContextMenu(m)

    def _quit_from_menu(self) -> None:
        log.info("Quit from the tray menu")
        self.qapp.quit()

    def _tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.MiddleClick):
            self.engine.toggle()

    def _quick_set(self, section: str, key: str, value) -> None:
        s = self.settings.copy()
        if getattr(getattr(s, section), key) == value:
            return
        if (section, key, value) == ("speaker", "verify", True) and not speaker.is_enrolled():
            self.act_voice.setChecked(False)
            self.open_enroll()
            return
        setattr(getattr(s, section), key, value)
        self._settings_changed(s)
        config.save(s)

    def _apply_ui_settings(self) -> None:
        s = self.settings
        for a, on in ((self.act_wake, s.wake.enabled), (self.act_voice, s.speaker.verify)):
            a.blockSignals(True)
            a.setChecked(on)
            a.blockSignals(False)
        self.act_wake.setText(f"Listen for “{s.wake.phrase}”")
        if s.general.mode in self.mode_actions:
            self.mode_actions[s.general.mode].setChecked(True)
        self.bar.wake_phrase = s.wake.phrase
        self.bar.shortcut = desktop.registered_shortcut()
        self.bar.set_state(self.state)
        self._update_bar_visibility()

    def _settings_changed(self, s: Settings) -> None:
        self.settings = s
        self.engine.apply_settings(s)
        self._apply_ui_settings()

    # ------------------------------------------------------------------
    # Engine events
    # ------------------------------------------------------------------
    @Slot(str)
    def _on_state(self, state: str) -> None:
        self.state = state
        self.tray.setIcon(state_icon(state, self.busy))
        labels = {"off": "Voice typing is off", "sleeping": f"Waiting for “{self.settings.wake.phrase}”",
                  "listening": "Listening — speak now"}
        self.tray.setToolTip(f"{APP_NAME}: {labels.get(state, state)}")
        self.act_toggle.setText("Stop voice typing" if state == "listening" else "Start voice typing")
        self.bar.set_state(state)
        self._update_bar_visibility()

    @Slot(bool)
    def _on_busy(self, busy: bool) -> None:
        self.busy = busy
        self.bar.set_busy(busy)
        self.tray.setIcon(state_icon(self.state, busy))

    @Slot(str, object)
    def _on_typed(self, text: str, info: dict) -> None:
        self.bar.show_text(text)
        log.info("typed via %s/%s in %.2fs+%.2fs", info.get("asr"), info.get("grammar"),
                 info.get("asr_seconds", 0), info.get("grammar_seconds", 0))

    @Slot(str, str)
    def _on_notice(self, message: str, kind: str) -> None:
        self.bar.show_detail(message)
        if kind == "debug" or not self.settings.general.notifications:
            return
        icon = {"error": QSystemTrayIcon.MessageIcon.Critical, "warn": QSystemTrayIcon.MessageIcon.Warning}.get(
            kind, QSystemTrayIcon.MessageIcon.Information)
        if self.tray.isVisible():
            self.tray.showMessage(APP_NAME, message, icon, 4000)

    # ------------------------------------------------------------------
    # Windows
    # ------------------------------------------------------------------
    def _update_bar_visibility(self) -> None:
        mode = self.settings.general.overlay
        if mode == "never":
            show = False
        elif mode == "always":
            show = True
        else:  # on native Wayland the bar would steal focus from the app being typed into
            show = self.state != "off" and self.floating_ok
        if show and not self.bar.isVisible():
            self.bar.place_default()
            self.bar.show()
        elif not show and self.bar.isVisible() and mode != "always":
            self.bar.hide()

    def _show_bar(self) -> None:
        self.bar.place_default()
        self.bar.show()
        if not self.floating_ok:
            self.bar.show_detail("Click back into your app before speaking")

    def open_settings(self) -> None:
        if self._settings_dialog is not None:
            self._settings_dialog.raise_()
            self._settings_dialog.activateWindow()
            return
        dlg = SettingsDialog(self.settings, self.engine)
        dlg.setWindowIcon(app_icon())
        dlg.saved.connect(self._settings_changed)
        dlg.enroll_requested.connect(self.open_enroll)
        dlg.finished.connect(lambda _r: setattr(self, "_settings_dialog", None))
        self._settings_dialog = dlg
        dlg.show()

    def open_enroll(self) -> None:
        if self._enroll_dialog is not None:
            self._enroll_dialog.raise_()
            return
        dlg = EnrollDialog(self.engine, self._settings_dialog)
        dlg.enrolled.connect(self._enrolled)
        dlg.finished.connect(lambda _r: setattr(self, "_enroll_dialog", None))
        self._enroll_dialog = dlg
        dlg.show()

    def _enrolled(self, turn_on_verify: bool) -> None:
        if turn_on_verify:
            self._quick_set("speaker", "verify", True)
        if self._settings_dialog is not None:
            self._settings_dialog._refresh_voice_status()

    def _about(self) -> None:
        QMessageBox.about(None, f"About {APP_NAME}",
                          f"<h3>{APP_NAME} {__version__}</h3>"
                          "<p>Voice typing for Linux: offline with Whisper, online when you want it.</p>"
                          f"<p>Settings: {paths.config_file()}<br>Log: {paths.log_file()}</p>")

    def _welcome(self) -> None:
        box = QMessageBox()
        box.setWindowIcon(app_icon())
        box.setWindowTitle(f"Welcome to {APP_NAME}")
        hotkey = self.settings.general.hotkey
        box.setText(f"<h3>{APP_NAME} is ready</h3>"
                    "<p>Click the microphone in the top bar (or press your shortcut), then talk: "
                    "every phrase is typed into the app you're using when you pause.</p>"
                    "<p>Say <i>“comma”</i>, <i>“new line”</i>, <i>“delete that”</i> or "
                    "<i>“stop listening”</i> while dictating.</p>")
        shortcut_btn = None
        if desktop.can_set_shortcut():
            if not desktop.registered_shortcut():
                shortcut_btn = box.addButton(f"Set shortcut {desktop.human_binding(hotkey)}",
                                             QMessageBox.ButtonRole.AcceptRole)
        else:
            box.setInformativeText("Keyboard shortcut: " + desktop.shortcut_help(hotkey))
        voice_btn = box.addButton("Register my voice", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Later", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if shortcut_btn is not None and box.clickedButton() is shortcut_btn:
            conflicts = desktop.shortcut_conflicts(hotkey)
            if conflicts:
                QMessageBox.information(None, APP_NAME, f"{hotkey} is used by {', '.join(conflicts)}. "
                                        "Pick another one in Settings → General.")
                self.open_settings()
            else:
                desktop.register_shortcut(hotkey)
                self._apply_ui_settings()
        elif box.clickedButton() is voice_btn:
            self.open_enroll()

    # ------------------------------------------------------------------
    # IPC (runs on the IPC thread)
    # ------------------------------------------------------------------
    def _ipc(self, command: str) -> str:
        cmd = command.strip().lower()
        if cmd == "ping":
            return "pong"
        if cmd == "toggle":
            return self.engine.toggle().value
        if cmd == "start":
            self.engine.start_listening()
            return self.engine.state.value
        if cmd == "stop":
            self.engine.stop_listening()
            return self.engine.state.value
        if cmd == "status":
            return json.dumps(self.engine.status())
        if cmd in ("settings", "quit", "reload", "show"):
            self.remote.emit(cmd, None)
            return "ok"
        return f"error: unknown command {cmd!r}"

    @Slot(str, object)
    def _on_remote(self, cmd: str, _arg) -> None:
        if cmd == "settings":
            self.open_settings()
        elif cmd == "show":
            self._show_bar()
        elif cmd == "reload":
            self._settings_changed(config.load())
            self.engine.reload_voice()
        elif cmd == "quit":
            log.info("Quit requested (vaani quit)")
            self.qapp.quit()


def run_gui(then: Optional[str] = None) -> int:
    _choose_platform()
    # Qt asks the host portal to register an app id; harmless when it fails.
    os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.services.warning=false")
    qapp = QApplication(sys.argv)
    qapp.setApplicationName(APP_NAME)
    qapp.setDesktopFileName("vaani")
    qapp.setWindowIcon(app_icon())
    qapp.setQuitOnLastWindowClosed(False)
    log.info("Qt platform: %s", QGuiApplication.platformName())

    app = VaaniApp(qapp)
    if not app.start():
        return 0
    if then:
        app._ipc(then) if then != "settings" else app.open_settings()

    # Let Ctrl+C / SIGTERM quit cleanly: Python handlers run only when the
    # interpreter gets control, so wake it up regularly.
    def on_signal(signum, _frame) -> None:
        log.info("Quit on signal %s (logout, shutdown or Ctrl+C)", signal.Signals(signum).name)
        qapp.quit()

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)
    heartbeat = QTimer()
    heartbeat.timeout.connect(lambda: None)
    heartbeat.start(300)

    code = qapp.exec()
    app.shutdown()
    log.info("Vaani stopped (exit code %s)", code)
    return code
