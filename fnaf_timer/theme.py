"""Colours, font and widget styling: a worn security-camera terminal."""

from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase

ASSETS = Path(__file__).resolve().parent.parent / "assets"

BLACK = "#070807"
PANEL = "#141613"
EDGE = "#5d6357"
TEXT = "#d5d9cc"
DIM = "#8f9688"
GREEN = "#a9c934"  # the selected camera on the map
RED = "#d8362a"

family = "monospace"


def font(size):
    f = QFont(family)
    f.setPixelSize(size)
    return f


STYLE = f"""
QWidget {{ background: {BLACK}; color: {TEXT}; font-family: "%FAMILY%"; font-size: 21px; }}
QLabel#description {{ color: {DIM}; }}
QLabel#heading {{ color: {TEXT}; }}
QPushButton, QComboBox, QSpinBox {{
    background: {PANEL}; border: 2px solid {EDGE}; padding: 3px 8px;
}}
QPushButton {{ text-transform: uppercase; }}
QPushButton:hover, QComboBox:hover, QSpinBox:hover {{ border-color: {TEXT}; }}
QPushButton:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {GREEN}; }}
QPushButton:pressed, QPushButton:checked {{
    background: {GREEN}; color: {BLACK}; border-color: {TEXT};
}}
QPushButton:disabled {{ color: {EDGE}; border-color: #30342d; }}
QPushButton#stop:enabled {{ color: #ff7468; border-color: {RED}; }}
QPushButton#stop:pressed {{ background: {RED}; color: {BLACK}; }}
QPushButton#pad {{ padding: 5px 0; }}
QLabel#ping {{ background: {RED}; color: white; border: 2px solid {TEXT}; padding: 6px 8px; }}
QComboBox::drop-down {{ border: none; width: 28px; }}
QComboBox::down-arrow {{ image: url("{(ASSETS / 'arrow.png').as_posix()}"); }}
QComboBox QAbstractItemView {{
    background: {PANEL}; border: 2px solid {EDGE};
    selection-background-color: {GREEN}; selection-color: {BLACK};
}}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; }}
QSlider::groove:horizontal {{ height: 8px; background: {PANEL}; border: 2px solid {EDGE}; }}
QSlider::sub-page:horizontal {{ background: {GREEN}; border: 2px solid {EDGE}; }}
QSlider::handle:horizontal {{ width: 12px; margin: -7px 0; background: {TEXT}; }}
QSlider::handle:horizontal:focus {{ background: {GREEN}; }}
QToolTip {{ background: {PANEL}; color: {TEXT}; border: 1px solid {EDGE}; }}
"""


def apply(app):
    global family
    loaded = QFontDatabase.addApplicationFont(str(ASSETS / "VT323-Regular.ttf"))
    if loaded >= 0:
        family = QFontDatabase.applicationFontFamilies(loaded)[0]
    app.setStyle("Fusion")
    app.setFont(font(21))
    app.setStyleSheet(STYLE.replace("%FAMILY%", family))
