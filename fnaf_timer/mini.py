"""The mini widget: a small timer that floats over the game.

It is a layer-shell surface, like a desktop panel. That keeps it above
fullscreen games, and it never takes the keyboard from them. While a night runs
it also ignores the mouse, so clicks reach the game underneath.
"""

import json
import os
import socket

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QGuiApplication, QPainter, QPen
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickPaintedItem

from . import theme

WIDTH, HEIGHT = 270, 92
MARGIN = 16  # from the top edge, until it is moved

# Lit up on a cue. Matches the audio bank, so eye and ear learn the same thing.
COLORS = {
    "cams_up": "#4fc3e8",
    "cams_down_mask": "#b07cf0",
    "mask_off": "#f0c040",
    "flash_anchor": "#f4f2d8",
    "soft_reminder": "#8fb8a0",
    "urgent_warning": "#ff4a3a",
    "milestone": "#ff9a3c",
}

LAYER_QML = b"""
import QtQuick
import org.kde.layershell as Shell

Window {
    property int left
    property int top
    color: "transparent"
    flags: Qt.FramelessWindowHint
    Shell.Window.scope: "fnaf-timer-mini"
    Shell.Window.layer: Shell.Window.LayerOverlay
    Shell.Window.keyboardInteractivity: Shell.Window.KeyboardInteractivityNone
    Shell.Window.activateOnShow: false
    Shell.Window.exclusionZone: -1
    Shell.Window.anchors: Shell.Window.AnchorTop | Shell.Window.AnchorLeft
    Shell.Window.margins.left: left
    Shell.Window.margins.top: top
}
"""

# Without layer-shell-qt: an ordinary window, which a fullscreen game may cover.
PLAIN_QML = b"""
import QtQuick

Window {
    property int left
    property int top
    x: left
    y: top
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
}
"""


def cursor():
    """The pointer's position on the desktop, or None if Hyprland isn't there."""
    path = os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), "hypr",
                        os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", ""), ".socket.sock")
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(0.05)
            s.connect(path)
            s.sendall(b"j/cursorpos")
            at = json.loads(s.recv(200))
            return QPointF(at["x"], at["y"])
    except (OSError, ValueError, KeyError):
        return None


class Face(QQuickPaintedItem):
    """Draws the widget and handles the mouse."""

    dragged = Signal()
    dropped = Signal()
    expand = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setWidth(WIDTH)
        self.setHeight(HEIGHT)
        self.setAcceptedMouseButtons(Qt.LeftButton)
        self.status = None
        self.movable = True
        self.covering = False  # sits where the night card is looked for
        self.grabbed = None

    def _button(self):
        return QRectF(WIDTH - 28, 8, 20, 18)

    def mousePressEvent(self, event):
        if self._button().contains(event.position()):
            self.expand.emit()
            return
        self.grabbed = event.position()

    def mouseMoveEvent(self, event):
        if self.grabbed is not None:
            self.dragged.emit()

    def mouseReleaseEvent(self, event):
        if self.grabbed is not None:
            self.grabbed = None
            self.dropped.emit()

    def mouseDoubleClickEvent(self, event):
        self.grabbed = None
        self.expand.emit()

    def _text(self, p, rect, flags, text, size, color):
        p.setFont(theme.font(size))
        p.setPen(QColor(color))
        p.drawText(rect, flags, text)

    def paint(self, p):
        s = self.status
        if s is None:
            return
        area = QRectF(0, 0, WIDTH, HEIGHT)
        lit = QColor(COLORS.get(s.flash_sound, theme.TEXT))
        p.setRenderHint(QPainter.Antialiasing, False)
        p.fillRect(area, QColor(7, 8, 7, 225))
        if s.flash:
            glow = QColor(lit)
            glow.setAlphaF(0.25 + 0.6 * s.flash)
            p.fillRect(area, glow)
        edge = lit if s.flash else QColor(theme.TEXT if s.tick else theme.EDGE)
        width = 6 if s.flash else 4 if s.tick else 2
        p.setPen(QPen(edge, width, Qt.SolidLine, Qt.SquareCap, Qt.MiterJoin))
        p.drawRect(area.adjusted(width / 2, width / 2, -width / 2, -width / 2))

        ink = theme.BLACK if s.flash > 0.35 else theme.TEXT
        inner = area.adjusted(12, 4, -12, -10)
        running = s.elapsed is not None
        tenths = int((s.elapsed or 0) * 10 + 1e-6)
        whole = f"{tenths // 600}:{tenths // 100 % 6}"
        self._text(p, inner, Qt.AlignLeft | Qt.AlignTop, whole, 46, ink)
        # Lit like in the main window: the part that 10-second loops count.
        self._text(p, inner.adjusted(QFontMetricsF(theme.font(46)).horizontalAdvance(whole), 0, 0, 0),
                   Qt.AlignLeft | Qt.AlignTop, f"{tenths // 10 % 10}.{tenths % 10}", 46,
                   ink if s.flash > 0.35 else theme.GREEN)

        soon = s.left is not None and s.left <= 1
        right = inner.adjusted(0, 6, -26 if self.movable else 0, 0)
        if s.left is not None and not s.flash:
            self._text(p, right, Qt.AlignRight | Qt.AlignTop, f"{s.left:.1f}", 32,
                       "#ff5a4c" if soon else theme.TEXT)
        if self.movable:
            p.setPen(QPen(QColor(ink), 2))
            p.drawRect(self._button().adjusted(3, 2, -3, -2))
            p.drawLine(self._button().topLeft() + QPointF(3, 5),
                       self._button().topRight() + QPointF(-3, 5))

        if s.flash:
            line = " / ".join(s.flash_actions)
        elif self.covering and self.movable:
            line = "Move me: covers auto-start"
        elif s.paused:
            line = "Paused"
        elif s.actions:
            line = " / ".join(s.actions)
        elif running:
            line = "Running"
        else:
            line = "Waiting for the night" if s.watching else "Ready"
        line = QFontMetricsF(theme.font(23)).elidedText(line.upper(), Qt.ElideRight, inner.width())
        self._text(p, inner, Qt.AlignLeft | Qt.AlignBottom, line, 23,
                   ink if s.flash else "#ff5a4c" if soon else theme.TEXT)
        if s.left is not None:
            # Full 3 seconds ahead, empty on the cue.
            bar = (WIDTH - 8) * min(1, s.left / 3)
            p.fillRect(QRectF(4, HEIGHT - 9, bar, 5), QColor("#ff5a4c" if soon else theme.GREEN))


class Mini(QObject):
    """The widget's window. Create it once; show and hide it as needed."""

    expand = Signal()
    moved = Signal(int, int)

    def __init__(self, position=None):
        super().__init__()
        self.position = position  # (left, top) on its screen, or None for the default
        self._engine = QQmlEngine()
        self.floats = QGuiApplication.platformName() == "wayland"
        self.window = self._create(LAYER_QML) if self.floats else None
        if self.window is None:
            self.floats = False
            self.window = self._create(PLAIN_QML)
        self.window.setWidth(WIDTH)
        self.window.setHeight(HEIGHT)
        self.window.setTitle("FNAF Timer Mini")
        self.face = Face(self.window.contentItem())
        self.face.dragged.connect(self._drag)
        self.face.dropped.connect(lambda: self.moved.emit(*self.position))
        self.face.expand.connect(self.expand)

    def _create(self, source):
        component = QQmlComponent(self._engine)
        component.setData(source, QUrl("mini.qml"))
        window = component.create()
        if window is None:
            print(f"Mini widget: {component.errorString().strip()}")
            return None
        self._component = component  # deleting it would delete the window
        return window

    @property
    def visible(self):
        return self.window.isVisible()

    def show(self, screen):
        self.window.setScreen(screen)
        if self.position is None:
            self.position = ((screen.geometry().width() - WIDTH) // 2, MARGIN)
        self._place(*self.position)
        self.window.show()

    def hide(self):
        self.window.hide()

    def _place(self, left, top):
        size = self.window.screen().geometry()
        self.position = (max(0, min(size.width() - WIDTH, round(left))),
                         max(0, min(size.height() - HEIGHT, round(top))))
        self.window.setProperty("left", self.position[0])
        self.window.setProperty("top", self.position[1])
        self.face.update()  # the move only takes effect with the next frame

    def _drag(self):
        # A layer surface isn't told where it is, so follow the pointer itself.
        at = cursor()
        if at is None:
            if not self.floats:
                self.window.startSystemMove()
            return
        at -= self.window.screen().geometry().topLeft()
        self._place(at.x() - self.face.grabbed.x(), at.y() - self.face.grabbed.y())

    def covers(self, region):
        """Whether it overlaps a region given as fractions of the screen."""
        size = self.window.screen().geometry()
        x, y, w, h = region
        return QRectF(*self.position, WIDTH, HEIGHT).intersects(
            QRectF(x * size.width(), y * size.height(), w * size.width(), h * size.height()))

    def show_status(self, status, region=None):
        movable = status.elapsed is None or status.paused
        covering = region is not None and self.covers(region)
        if (status, movable, covering) == (self.face.status, self.face.movable, self.face.covering):
            return
        self.window.setFlag(Qt.WindowTransparentForInput, not movable)
        self.face.status, self.face.movable, self.face.covering = status, movable, covering
        self.face.update()
