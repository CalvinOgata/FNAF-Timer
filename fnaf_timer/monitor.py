"""The camera feed: night clock, countdown, and something in the dark."""

import math
import os

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QWidget

from . import theme

FLASH = 0.35  # seconds the light stays on after a hit
NOISE_FRAMES = 6


def _noise():
    w, h = 160, 100
    data = bytes(v // 5 for v in os.urandom(w * h))
    image = QImage(data, w, h, w, QImage.Format_Grayscale8)
    return QPixmap.fromImage(image)


class Monitor(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(560, 215)
        self._noise = [_noise() for _ in range(NOISE_FRAMES)]
        self._frame = 0
        self._state = None

    def show_state(self, **state):
        # Hold the static still while the game has focus, to stay out of its way.
        moving = self.window().isActiveWindow()
        if state == self._state and not moving:
            return
        self._state = state
        if moving:
            self._frame += 1
        self.setAccessibleName(state["status"])
        self.update()

    def paintEvent(self, _):
        if not self._state:
            return
        s = self._state
        running = s["elapsed"] is not None
        # Seconds to the next cue and since the last one, or None.
        left, since = s["left"], s["since"]
        light = max(0.0, 1 - since / FLASH) if since is not None else 0.0
        # How close the next cue is, from 0 (just fired) to 1 (now).
        danger = 1 - left / (left + (since or 0) or 1) if left is not None else 0.0
        if since is None and left is not None:
            danger = max(0.0, 1 - left / 5)

        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor("#050605"))
        self._hallway(p, w, h, light)
        if running and not light:
            self._eyes(p, w / 2, h * 0.47, danger)
        p.setOpacity(0.55)
        p.drawPixmap(self.rect(), self._noise[self._frame // 2 % NOISE_FRAMES])
        p.setOpacity(1)
        self._overlay(p, w, h, s, danger)
        for y in range(0, h, 4):
            p.fillRect(0, y, w, 1, QColor(0, 0, 0, 90))
        p.setPen(QPen(QColor(theme.EDGE), 3))
        p.drawRect(1, 1, w - 3, h - 3)

    def _hallway(self, p, w, h, light):
        beam = QRadialGradient(QPointF(w / 2, h * 0.5), w * 0.42)
        beam.setColorAt(0, QColor(225, 228, 190, int(35 + 170 * light)))
        beam.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillRect(self.rect(), beam)
        # A corridor in one-point perspective, ending in a black doorway.
        door = QRectF(w * 0.41, h * 0.27, w * 0.18, h * 0.42)
        p.setPen(QPen(QColor(110, 118, 100, int(70 + 120 * light)), 2))
        for corner, end in ((QPointF(0, 0), door.topLeft()), (QPointF(w, 0), door.topRight()),
                            (QPointF(0, h), door.bottomLeft()), (QPointF(w, h), door.bottomRight())):
            p.drawLine(corner, end)
        p.setBrush(QColor(0, 0, 0, 235))
        p.drawRect(door)
        p.setBrush(Qt.NoBrush)

    def _eyes(self, p, x, y, danger):
        """Two lit eyes that brighten and come closer until you flash."""
        size = 3 + 6 * danger ** 2
        gap = 13 + 14 * danger ** 2
        p.setPen(Qt.NoPen)
        for side in (-1, 1):
            centre = QPointF(x + side * gap, y)
            glow = QRadialGradient(centre, size * 3)
            glow.setColorAt(0, QColor(255, 214, 120, int(160 * danger)))
            glow.setColorAt(1, QColor(255, 120, 40, 0))
            p.setBrush(glow)
            p.drawEllipse(centre, size * 3, size * 3)
            p.setBrush(QColor(255, 244, 214, int(40 + 215 * danger)))
            p.drawEllipse(centre, size, size)
        p.setBrush(Qt.NoBrush)

    def _text(self, p, rect, flags, text, size, color=theme.TEXT):
        p.setFont(theme.font(size))
        p.setPen(QColor(color))
        p.drawText(rect, flags, text)

    def _overlay(self, p, w, h, s, danger):
        elapsed = s["elapsed"]
        running = elapsed is not None
        area = QRectF(16, 10, w - 32, h - 22)
        live = running or s["watching"]
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.RED if live else theme.EDGE))
        p.drawEllipse(QPointF(26, 27), 8, 8)
        p.setBrush(Qt.NoBrush)
        self._text(p, area.adjusted(26, 2, 0, 0), Qt.AlignLeft | Qt.AlignTop,
                   "REC" if live else "OFFLINE", 28)

        self._clock(p, area, elapsed or 0.0)
        hour = min(6, int(elapsed / s["night_length"] * 6)) if running else 0
        self._text(p, area.adjusted(0, 46, 0, 0), Qt.AlignRight | Qt.AlignTop,
                   f"{hour or 12} AM", 28, theme.DIM)
        status = QRectF(area.left(), area.top(), area.width() * 0.34, area.height() - 8)
        self._text(p, status, Qt.AlignLeft | Qt.AlignBottom | Qt.TextWordWrap,
                   s["status"].upper(), 22)
        left = s["left"]
        if left is None:
            return

        color = "#ff5a4c" if left <= 1 else theme.TEXT
        # Drains like a music box that needs winding.
        pie = QRectF(area.right() - 46, area.bottom() - 56, 44, 44)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(color), 2))
        p.drawEllipse(pie)
        p.setBrush(QColor(color))
        p.drawPie(pie.adjusted(5, 5, -5, -5), 90 * 16, int((1 - danger) * 360 * 16))
        p.setRenderHint(QPainter.Antialiasing, False)
        p.setPen(Qt.NoPen)
        p.drawRect(QRectF(3, h - 9, (w - 6) * (1 - danger), 6))
        p.setBrush(Qt.NoBrush)
        label = QRectF(area.left() + area.width() * 0.36, area.top(),
                       area.width() * 0.64 - 58, area.height() - 8)
        self._text(p, label, Qt.AlignRight | Qt.AlignBottom | Qt.TextWordWrap,
                   f"{' / '.join(s['actions'])}\n{math.ceil(left * 10) / 10:.1f}s", 24, color)

    def _clock(self, p, area, elapsed):
        """The night time, with the part that 10-second loops count lit up."""
        tenths = int(elapsed * 10 + 1e-6)
        beat = f"{tenths // 10 % 10}.{tenths % 10}"
        self._text(p, area, Qt.AlignRight | Qt.AlignTop, beat, 48, theme.GREEN)
        width = QFontMetricsF(theme.font(48)).horizontalAdvance(beat)
        self._text(p, area.adjusted(0, 0, -width, 0), Qt.AlignRight | Qt.AlignTop,
                   f"{tenths // 600}:{tenths // 100 % 6}", 48)
