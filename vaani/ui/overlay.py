"""The floating voice bar.

It never takes keyboard focus (on X11/XWayland), so the text keeps going to the
app you are typing in. Drag it anywhere; click the mic to start/stop.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from .. import desktop
from .icons import STATE_COLORS, draw_mic


class MicButton(QWidget):
    clicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(QSize(52, 52))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.state = "off"
        self.level = 0.0  # 0..1
        self.busy = False
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)

    def set_state(self, state: str) -> None:
        self.state = state
        self.level = 0.0
        self._animate()

    def set_busy(self, busy: bool) -> None:
        self.busy = busy
        self._animate()

    def set_level(self, level: float) -> None:
        if self.state == "listening":
            self.level = max(self.level, level)

    def _animate(self) -> None:
        """Run the timer only while something moves: an idle bar must not keep the CPU awake."""
        if self.state != "listening" and not self.busy:
            self._timer.stop()
        elif not self._timer.isActive():
            self._timer.start()
        self.update()

    def _tick(self) -> None:
        self._phase = (self._phase + 0.08) % 1.0
        self.level *= 0.85  # decay between level updates
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        color = QColor(STATE_COLORS.get(self.state, STATE_COLORS["off"]))
        if self.state == "listening":
            ring = 2 + 6 * min(1.0, self.level)
            halo = QColor(color)
            halo.setAlpha(90)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(halo)
            p.drawEllipse(r.adjusted(-ring / 2, -ring / 2, ring / 2, ring / 2))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(r.adjusted(3, 3, -3, -3))
        draw_mic(p, r.adjusted(11, 9, -11, -9), QColor("white"))
        if self.busy:
            pen = QPen(QColor("#f59e0b"), 3)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(r, int(-self._phase * 360 * 16), 90 * 16)
        p.end()

    def mouseReleaseEvent(self, e: QMouseEvent) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()


class VoiceBar(QWidget):
    toggle_requested = Signal()
    settings_requested = Signal()

    HINTS = {
        "off": "Voice typing is off",
        "sleeping": "Say “{wake}” to start",
        "listening": "Listening…",
    }

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWindowTitle("Vaani voice typing")
        self.wake_phrase = "wake up"
        self.shortcut = ""
        self._drag_offset: Optional[QPoint] = None

        self.mic = MicButton(self)
        self.mic.clicked.connect(self.toggle_requested)
        self.status = QLabel(self.HINTS["off"])
        f = QFont(self.status.font())
        f.setBold(True)
        self.status.setFont(f)
        self.detail = QLabel("")
        self.detail.setStyleSheet("color: rgba(255,255,255,0.75);")
        self.detail.setFixedWidth(260)

        text_col = QVBoxLayout()
        text_col.setSpacing(0)
        text_col.addWidget(self.status)
        text_col.addWidget(self.detail)

        gear = QToolButton()
        gear.setText("⚙")
        gear.setToolTip("Settings")
        gear.clicked.connect(self.settings_requested)
        close = QToolButton()
        close.setText("✕")
        close.setToolTip("Hide the voice bar (the tray icon stays)")
        close.clicked.connect(self.hide)
        for b in (gear, close):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setAutoRaise(True)
            b.setStyleSheet("QToolButton{color:white;font-size:15px;border:none;padding:4px;}"
                            "QToolButton:hover{background:rgba(255,255,255,0.15);border-radius:6px;}")

        row = QHBoxLayout(self)
        row.setContentsMargins(10, 8, 8, 8)
        row.setSpacing(10)
        row.addWidget(self.mic)
        row.addLayout(text_col, 1)
        row.addWidget(gear)
        row.addWidget(close)
        self.setStyleSheet("QLabel{color:white;}")
        self.resize(420, 68)

    # -- updates from the app -------------------------------------------
    def set_state(self, state: str) -> None:
        self.mic.set_state(state)
        hint = self.HINTS.get(state, "").format(wake=self.wake_phrase)
        if state == "off" and self.shortcut:
            hint += f" — press {desktop.human_binding(self.shortcut)}"
        self.status.setText(hint)
        if state == "listening":
            self.detail.setText("Speak naturally; pause to type each phrase")

    def set_level(self, db: float, _speaking: bool) -> None:
        self.mic.set_level(max(0.0, min(1.0, (db + 55.0) / 40.0)))

    def set_busy(self, busy: bool) -> None:
        self.mic.set_busy(busy)

    def show_text(self, text: str) -> None:
        fm = QFontMetrics(self.detail.font())
        flat = " ".join(text.split())
        self.detail.setText(fm.elidedText(flat, Qt.TextElideMode.ElideLeft, self.detail.width()))
        self.detail.setToolTip(text)

    def show_detail(self, message: str) -> None:
        self.show_text(message)

    def place_default(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        self.move(geo.center().x() - self.width() // 2, geo.bottom() - self.height() - 48)

    # -- painting & dragging ---------------------------------------------
    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(24, 24, 27, 235))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 20, 20)
        p.end()

    def mousePressEvent(self, e: QMouseEvent) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            handle = self.windowHandle()
            if handle is not None and handle.startSystemMove():
                return  # compositor-driven move (works on Wayland too)
            self._drag_offset = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e: QMouseEvent) -> None:  # noqa: N802
        if self._drag_offset is not None:
            self.move(e.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, _e: QMouseEvent) -> None:  # noqa: N802
        self._drag_offset = None

