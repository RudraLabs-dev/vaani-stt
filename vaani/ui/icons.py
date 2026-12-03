"""Icons drawn at runtime, so the app ships no image assets besides its logo."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

STATE_COLORS = {
    "off": "#6b7280",
    "sleeping": "#2563eb",
    "listening": "#dc2626",
}
LOGO = Path(__file__).resolve().parent.parent / "resources" / "vaani.svg"


def draw_mic(p: QPainter, rect: QRectF, color: QColor) -> None:
    """Microphone glyph centred in ``rect``."""
    w, h = rect.width(), rect.height()
    cx, top = rect.center().x(), rect.top()
    pen = QPen(color, max(1.5, w * 0.075), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    body = QRectF(cx - w * 0.14, top + h * 0.12, w * 0.28, h * 0.44)
    p.drawRoundedRect(body, w * 0.14, w * 0.14)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    arc = QRectF(cx - w * 0.25, top + h * 0.22, w * 0.5, h * 0.48)
    p.drawArc(arc, 180 * 16, 180 * 16)
    p.drawLine(QPointF(cx, top + h * 0.70), QPointF(cx, top + h * 0.82))
    p.drawLine(QPointF(cx - w * 0.14, top + h * 0.84), QPointF(cx + w * 0.14, top + h * 0.84))


def state_icon(state: str, busy: bool = False, size: int = 64) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    bg = QColor(STATE_COLORS.get(state, STATE_COLORS["off"]))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(bg)
    p.drawEllipse(QRectF(2, 2, size - 4, size - 4))
    draw_mic(p, QRectF(size * 0.18, size * 0.14, size * 0.64, size * 0.72), QColor("white"))
    if state == "sleeping":  # small "zz" badge: waiting for the wake phrase
        p.setBrush(QColor("#93c5fd"))
        p.drawEllipse(QRectF(size * 0.66, size * 0.02, size * 0.32, size * 0.32))
    if busy:
        p.setBrush(QColor("#f59e0b"))
        p.drawEllipse(QRectF(size * 0.66, size * 0.66, size * 0.32, size * 0.32))
    p.end()
    return QIcon(pm)


def app_icon() -> QIcon:
    if LOGO.exists():
        return QIcon(str(LOGO))
    return state_icon("listening")

