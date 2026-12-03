"""The floating voice bar (like the Windows voice typing panel).

It never takes keyboard focus (on X11/XWayland), so the text keeps going to the
app you are typing in. Drag it anywhere; click the mic to start/stop.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from .icons import STATE_COLORS, draw_mic


class MicButton(QWidget):
    clicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(QSize(52, 52))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.state = "off"
        self.level = 0.0  # 0..1
        self.speaking = False
        self.busy = False
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(40)

    def _tick(self) -> None:
        self._phase = (self._phase + 0.08) % 1.0
        self.level *= 0.85  # decay between level updates
        if self.state != "off" or self.busy:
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
        self._drag_offset = None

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

        gear = QToolButton(text="⚙")
        gear.setToolTip("Settings")
        gear.clicked.connect(self.settings_requested)
        close = QToolButton(text="✕")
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
        self.mic.state = state
        hint = self.HINTS.get(state, "").format(wake=self.wake_phrase)
        if state == "off" and self.shortcut:
            hint += f" — press {self.shortcut}"
        self.status.setText(hint)
        if state == "listening":
            self.detail.setText("Speak naturally; pause to type each phrase")
        self.mic.update()

    def set_level(self, db: float, speaking: bool) -> None:
        self.mic.level = max(self.mic.level, max(0.0, min(1.0, (db + 55.0) / 40.0)))
        self.mic.speaking = speaking

    def set_busy(self, busy: bool) -> None:
        self.mic.busy = busy
        self.mic.update()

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

