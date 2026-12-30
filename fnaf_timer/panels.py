"""The tabs: strategy cheat sheet, pre-clicks, sounds and hotkeys."""

import re

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QCheckBox, QGridLayout, QHBoxLayout, QKeySequenceEdit, QLabel, QLineEdit,
    QProgressBar, QPushButton, QScrollArea, QSlider, QVBoxLayout, QWidget,
)

from .presets import MAX_LEAD

PADS = (4.0, 3.0, 2.0, 1.5, 1.0, 0.75, 0.5, 0.25)
STEADY = (4.0, 3.0, 2.0, 1.0)  # a tick every second between 5 s cues


def clock(seconds):
    whole = int(seconds)
    tenths = f"{seconds % 1:.2f}"[1:].rstrip("0").rstrip(".")
    return f"{whole // 60}:{whole % 60:02}{tenths}"


def dim(text):
    label = QLabel(text, wordWrap=True)
    label.setObjectName("description")
    label.setTextFormat(Qt.PlainText)
    return label


class _Body(QWidget):
    """Grows to fit wrapped text, which Qt leaves out of a minimum height."""

    def event(self, event):
        handled = super().event(event)
        if event.type() in (QEvent.Resize, QEvent.LayoutRequest) and self.layout():
            self.setMinimumHeight(self.layout().totalHeightForWidth(self.width()))
        return handled


class Panel(QScrollArea):
    """A scrolling tab whose contents can be rebuilt."""

    def __init__(self):
        super().__init__(widgetResizable=True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.rebuild()

    def rebuild(self):
        body = _Body()
        self.box = QVBoxLayout(body)
        self.box.setSpacing(6)
        self.setWidget(body)  # deletes the previous one


class StrategyPanel(Panel):
    toggled = Signal(str, bool)

    def show_setup(self, setup):
        self.rebuild()
        preset = setup.preset
        self.switches = {}
        notes = QLabel(preset.notes, wordWrap=True)
        notes.setTextFormat(Qt.PlainText)
        self.box.addWidget(notes)
        for item in preset.loops + preset.countdowns:
            switch = QCheckBox(item.label.replace("&", "&&"))
            switch.setChecked(item.id in setup.enabled)
            switch.toggled.connect(lambda on, id=item.id: self.toggled.emit(id, on))
            self.switches[item.id] = switch
            self.box.addWidget(switch)
        lines = []
        for loop in preset.loops:
            width = 2 if loop.period >= 10 else 1
            for cue in loop.cues:
                window = f"  ({cue.window[0]:g}-{cue.window[1]:g})" if cue.window else ""
                lines.append(f"{loop.period:g}s loop  :{cue.at:0{width + 2}.1f}  {cue.action}{window}")
        lines += [f"once  {clock(cue.at)}  {cue.action}" for cue in preset.one_shots]
        for countdown in preset.countdowns:
            lines += [f"[{countdown.hotkey}] +{cue.at:g}s  {cue.action}" for cue in countdown.cues]
        self.box.addWidget(dim("\n".join(lines)))
        self.box.addStretch(1)


class LeadInPanel(Panel):
    changed = Signal(tuple)  # seconds before a cue, longest first

    def __init__(self, default):
        super().__init__()
        self.leads = set()
        self.box.addWidget(dim("Soft clicks before each cue, in seconds. Saved for each strategy. "
                               "Cues that follow another closely have none."))
        presets = QHBoxLayout()
        self.presets = []
        for text, leads in (("None", ()), ("Default", default), ("Every second", STEADY)):
            button = QPushButton(text, checkable=True)
            button.clicked.connect(lambda _, leads=leads: self._choose(leads))
            presets.addWidget(button)
            self.presets.append((button, set(leads)))
        self.box.addLayout(presets)

        row = QHBoxLayout()
        row.setSpacing(4)
        self.pads = []
        for lead in PADS:
            pad = QPushButton(f"{lead:g}", checkable=True)
            pad.setObjectName("pad")
            pad.setMinimumWidth(30)
            pad.setToolTip(f"Click {lead:g}s before the cue")
            pad.setAccessibleName(pad.toolTip())
            pad.clicked.connect(lambda on, lead=lead: self._choose(
                self.leads | {lead} if on else self.leads - {lead}))
            row.addWidget(pad, 1)
            self.pads.append((pad, lead))
        hit = QLabel("CUE")
        hit.setObjectName("ping")
        row.addWidget(hit)
        self.box.addLayout(row)

        custom = QHBoxLayout()
        custom.addWidget(QLabel("Custom"))
        self.custom = QLineEdit(placeholderText="e.g. -1.0, -0.5, -0.25")
        self.custom.editingFinished.connect(self._typed)
        custom.addWidget(self.custom)
        self.box.addLayout(custom)
        self.problem = QLabel()
        self.problem.setObjectName("problem")
        self.box.addWidget(self.problem)
        self.box.addStretch(1)

    def show_leads(self, leads):
        self.leads = set(leads)
        self.problem.clear()
        for button, preset in self.presets:
            button.setChecked(preset == self.leads)
        for pad, lead in self.pads:
            pad.setChecked(lead in self.leads)
        self.custom.setText(", ".join(f"-{n:g}" for n in sorted(self.leads, reverse=True)))

    def _choose(self, leads):
        self.show_leads(leads)
        self.changed.emit(tuple(sorted(self.leads, reverse=True)))

    def _typed(self):
        try:
            leads = {round(abs(float(n)), 3) for n in re.split(r"[,\s]+", self.custom.text()) if n}
        except ValueError:
            leads = {0}
        if not all(0.01 <= n <= MAX_LEAD for n in leads):
            self.problem.setText(f"Use numbers from 0.01 to {MAX_LEAD:g}, separated by commas")
        elif leads != self.leads:
            self._choose(leads)
        else:
            self.show_leads(leads)


class SoundPanel(Panel):
    preview = Signal(str)
    volume = Signal(str, int)

    def __init__(self, bank, volumes):
        super().__init__()
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        for row, (name, tone) in enumerate(bank.items()):
            play = QPushButton(name)
            play.setObjectName("small")
            play.setToolTip(f"Play {name}")
            play.clicked.connect(lambda _, name=name: self.preview.emit(name))
            slider = QSlider(Qt.Horizontal, minimum=0, maximum=100, value=volumes[name])
            slider.setFixedWidth(110)
            slider.setAccessibleName(f"{name} volume")
            slider.valueChanged.connect(lambda value, name=name: self.volume.emit(name, value))
            grid.addWidget(play, row, 0)
            grid.addWidget(dim(tone.role), row, 1)
            grid.addWidget(slider, row, 2)
        self.box.addLayout(grid)
        self.box.addStretch(1)


class HotkeyPanel(Panel):
    changed = Signal(str, str)  # action, key sequence ("" for none)

    def show_keys(self, rows, note):
        """rows: (action, label, sequence)."""
        self.rebuild()
        self.box.addWidget(dim(note))
        grid = QGridLayout()
        grid.setColumnStretch(0, 1)
        self.editors = {}
        for row, (action, label, sequence) in enumerate(rows):
            editor = QKeySequenceEdit(QKeySequence(sequence), clearButtonEnabled=True)
            editor.setMaximumSequenceLength(1)
            editor.setFixedWidth(200)
            editor.setAccessibleName(label)
            editor.editingFinished.connect(lambda action=action, editor=editor: self.changed.emit(
                action, editor.keySequence().toString(QKeySequence.PortableText)))
            grid.addWidget(QLabel(label.replace("&", "&&")), row, 0)
            grid.addWidget(editor, row, 1)
            self.editors[action] = editor
        self.box.addLayout(grid)
        self.problem = QLabel(wordWrap=True)
        self.problem.setObjectName("problem")
        self.box.addWidget(self.problem)
        self.box.addStretch(1)


class CountdownBar(QWidget):
    """A hotkey timer: press the button or its key to restart it."""

    pressed = Signal(str)

    def __init__(self, countdown, key):
        super().__init__()
        self.countdown = countdown
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        button = QPushButton(f"Start [{key}]" if key else "Start")
        button.setToolTip(f"Start or restart: {countdown.label}")
        button.clicked.connect(lambda: self.pressed.emit(countdown.id))
        self.bar = QProgressBar(maximum=1000)
        layout.addWidget(button)
        layout.addWidget(self.bar, 1)
        self.show_left(None)

    def show_left(self, left):
        """left: seconds, or None when not running."""
        if left is None:
            self.bar.setValue(0)
            self.bar.setFormat(self.countdown.label.replace("%", "%%"))
            return
        done = self.countdown.duration - left
        coming = next((c for c in self.countdown.cues if c.at > done), None)
        action = coming.action if coming else self.countdown.cues[-1].action if self.countdown.cues else ""
        self.bar.setValue(round(1000 * left / self.countdown.duration))
        self.bar.setFormat(f"{left:.1f}s  {action}".replace("%", "%%"))
        urgent = bool(self.countdown.cues) and done >= self.countdown.cues[-1].at - 0.8
        if self.bar.property("urgent") != urgent:
            self.bar.setProperty("urgent", urgent)
            self.bar.style().unpolish(self.bar)
            self.bar.style().polish(self.bar)
