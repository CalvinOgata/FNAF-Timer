"""Lets the user choose which beats tick before each hit."""

import math

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import schedule

STEP = 0.5
MAX_PADS = 11  # longer cycles show only the last beats before the hit


class TickEditor(QWidget):
    changed = Signal(tuple)  # seconds before the hit, longest first

    def __init__(self, cue, default):
        super().__init__()
        self.ticks = {float(t) for t in cue.count_in}
        heading = QLabel(f"{cue.name.upper()} // EVERY {cue.every:g}s")
        heading.setObjectName("heading")

        presets = QHBoxLayout()
        self.presets = []
        for text, ticks in (("No ticks", ()), ("Before ping", default),
                            ("Every second", schedule.every_second(cue))):
            button = QPushButton(text, checkable=True)
            button.clicked.connect(lambda _, ticks=ticks: self._set(ticks))
            presets.addWidget(button)
            self.presets.append((button, {float(t) for t in ticks}))

        row = QHBoxLayout()
        row.setSpacing(4)
        self.pads = []
        count = min(MAX_PADS, math.ceil(cue.every / STEP) - 1)
        for n in range(count, 0, -1):
            lead = n * STEP
            pad = QPushButton(f"{lead:g}", checkable=True)
            pad.setObjectName("pad")
            pad.setMinimumWidth(30)
            pad.setToolTip(f"Tick {lead:g}s before the hit")
            pad.setAccessibleName(pad.toolTip())
            pad.clicked.connect(lambda on, lead=lead: self._set(
                self.ticks | {lead} if on else self.ticks - {lead}))
            row.addWidget(pad, 1)
            self.pads.append((pad, lead))
        hit = QLabel(cue.sound.upper())
        hit.setObjectName("ping")
        row.addWidget(hit)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(heading)
        layout.addLayout(presets)
        layout.addLayout(row)
        self._show()

    def _set(self, ticks):
        self.ticks = {float(t) for t in ticks}
        self._show()
        self.changed.emit(tuple(sorted(self.ticks, reverse=True)))

    def _show(self):
        for button, ticks in self.presets:
            button.setChecked(ticks == self.ticks)
        for pad, lead in self.pads:
            pad.setChecked(lead in self.ticks)
