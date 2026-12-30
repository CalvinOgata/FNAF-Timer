"""The window."""

import os
import time
from dataclasses import replace

from PySide6.QtCore import QObject, QSettings, Qt, QTimer, Signal
from PySide6.QtNetwork import QLocalServer
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFormLayout, QHBoxLayout, QLabel, QPushButton,
    QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from . import control, schedule, theme
from .audio import Player
from .detector import Watcher
from .monitor import Monitor
from .strategies import load_games
from .ticks import TickEditor


class WatchSignals(QObject):
    """Carries results from the detector thread to the window."""

    started = Signal(object, float)  # watch token, monotonic time
    status = Signal(object, str)


class Window(QWidget):
    def __init__(self, player, settings, games, errors):
        super().__init__()
        self.setWindowTitle("FNAF Timer")
        self.player = player
        self.settings = settings
        self.games = games
        self.t0 = None  # monotonic start of the night while running
        self.watcher = None
        self.watch_token = None
        self.watch_status = ""
        self.signals = WatchSignals()
        self.signals.started.connect(self._night_started)
        self.signals.status.connect(self._watch_status)

        self.game_box = QComboBox()
        self.strategy_box = QComboBox()
        self.description = QLabel(wordWrap=True)
        self.description.setObjectName("description")
        self.monitor = Monitor()
        self.cues = ()  # the strategy's cues with the user's own ticks
        self.tick_editors = QVBoxLayout()
        self.arm_button = QPushButton("Arm")
        self.arm_button.setToolTip("Start automatically when the night begins")
        self.start_button = QPushButton("Start now")
        self.stop_button = QPushButton("Stop")
        self.stop_button.setObjectName("stop")
        self.volume = QSlider(Qt.Horizontal, minimum=0, maximum=100)
        self.offset = QSpinBox(minimum=-2000, maximum=2000, singleStep=10, suffix=" ms")
        self.offset.setToolTip("Negative plays cues earlier, positive later")
        test_button = QPushButton("Test sound")

        form = QFormLayout()
        form.addRow("Game", self.game_box)
        form.addRow("Strategy", self.strategy_box)
        form.setVerticalSpacing(6)
        buttons = QHBoxLayout()
        for button in (self.arm_button, self.start_button, self.stop_button):
            buttons.addWidget(button)
        sound = QHBoxLayout()
        sound.addWidget(QLabel("Volume"))
        sound.addWidget(self.volume, 1)
        sound.addWidget(test_button)
        sound.addWidget(QLabel("Offset"))
        sound.addWidget(self.offset)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addWidget(self.monitor, 1)
        layout.addLayout(buttons)
        layout.addLayout(form)
        layout.addWidget(self.description)
        layout.addLayout(self.tick_editors)
        layout.addLayout(sound)
        if errors:
            layout.addWidget(QLabel("Some files were skipped:\n" + "\n".join(errors), wordWrap=True))

        for game in games:
            self.game_box.addItem(game.name, game.id)
        self.game_box.currentIndexChanged.connect(self._game_changed)
        self.strategy_box.currentIndexChanged.connect(self._strategy_changed)
        self.volume.valueChanged.connect(self._volume_changed)
        self.offset.valueChanged.connect(self._offset_changed)
        self.arm_button.clicked.connect(self.arm)
        self.start_button.clicked.connect(lambda: self.start(time.monotonic()))
        self.stop_button.clicked.connect(self.stop)
        test_button.clicked.connect(self._test_sound)

        self.volume.setValue(int(settings.value("volume", 70)))
        self._volume_changed(self.volume.value())
        self.offset.setValue(int(settings.value("offset", 0)))
        saved_strategy = settings.value("strategy")
        self.game_box.setCurrentIndex(max(0, self.game_box.findData(settings.value("game"))))
        self._game_changed()
        self.strategy_box.setCurrentIndex(max(0, self.strategy_box.findData(saved_strategy)))

        self.timer = QTimer(self, interval=50)
        self.timer.timeout.connect(self._refresh)
        self.timer.start()
        self._refresh()

    @property
    def game(self):
        index = self.game_box.currentIndex()
        return self.games[index] if index >= 0 else None

    @property
    def strategy(self):
        index = self.strategy_box.currentIndex()
        return self.game.strategies[index] if self.game and index >= 0 else None

    def _game_changed(self):
        self._stop_all()
        self.strategy_box.clear()
        for strategy in self.game.strategies if self.game else ():
            self.strategy_box.addItem(strategy.name, strategy.id)

    def _strategy_changed(self):
        self._stop_all()
        while item := self.tick_editors.takeAt(0):
            item.widget().hide()
            item.widget().deleteLater()
        self.cues = ()
        if self.strategy:
            self.settings.setValue("game", self.game.id)
            self.settings.setValue("strategy", self.strategy.id)
            self.cues = tuple(self._with_saved_ticks(c) for c in self.strategy.cues)
            for i, cue in enumerate(self.cues):
                editor = TickEditor(cue, self.strategy.cues[i].count_in)
                editor.changed.connect(lambda ticks, i=i: self._ticks_changed(i, ticks))
                self.tick_editors.addWidget(editor)
        self.description.setText(self.strategy.description if self.strategy else "")
        self._fit_height()

    def _fit_height(self):
        # Qt leaves wrapped text out of a window's minimum height.
        self.layout().activate()
        self.setMinimumHeight(self.layout().totalHeightForWidth(self.width()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_height()

    def _ticks_key(self, cue):
        return f"ticks/{self.game.id}/{self.strategy.id}/{cue.name}"

    def _with_saved_ticks(self, cue):
        saved = self.settings.value(self._ticks_key(cue))
        if saved is None:
            return cue
        try:
            # Stored as "2 1" because commas turn into lists in settings files.
            ticks = tuple(float(n) for n in str(saved).split())
        except ValueError:
            return cue
        return replace(cue, count_in=tuple(t for t in ticks if 0 < t < cue.every))

    def _ticks_changed(self, index, ticks):
        cue = replace(self.cues[index], count_in=ticks)
        self.cues = (*self.cues[:index], cue, *self.cues[index + 1:])
        self.settings.setValue(self._ticks_key(cue), " ".join(f"{t:g}" for t in ticks))
        self.player.replace(schedule.sounds(self.cues, self.game.night_length))

    def _volume_changed(self, value):
        self.player.volume = (value / 100) ** 2  # closer to how loudness is heard
        self.settings.setValue("volume", value)

    def _offset_changed(self, value):
        self.player.offset = value / 1000
        self.settings.setValue("offset", value)

    def _test_sound(self):
        self.player.play(self.strategy.cues[0].sound if self.strategy else "ping")

    def arm(self):
        if self.watcher or not self.strategy or not self.game.night_card:
            return
        token = self.watch_token = object()
        self.watch_status = "Watching for the night to start"
        self.watcher = Watcher(
            self.game.night_card,
            lambda t: self.signals.started.emit(token, t),
            lambda s: self.signals.status.emit(token, s),
        )
        self._refresh()

    def _night_started(self, token, t0):
        if token is self.watch_token:
            self.start(t0)

    def _watch_status(self, token, text):
        if token is self.watch_token:
            self.watch_status = text

    def start(self, t0):
        if not self.strategy:
            return
        self.t0 = t0
        self.player.start(schedule.sounds(self.cues, self.game.night_length), t0)
        self._refresh()

    def _stop_cues(self):
        self.t0 = None
        self.player.stop()

    def _stop_all(self):
        self._stop_cues()
        if self.watcher:
            self.watcher.close()
        self.watcher = self.watch_token = None

    def stop(self):
        """Stops the cues; if none are running, stops watching too."""
        if self.t0 is not None:
            self._stop_cues()
        else:
            self._stop_all()
        self._refresh()

    def _refresh(self):
        now = time.monotonic()
        if self.t0 is not None and now - self.t0 >= self.game.night_length:
            self._stop_cues()
        running = self.t0 is not None
        text = "Running" if running else "Idle"
        if self.watcher:
            text = f"Running · {self.watch_status}" if running else self.watch_status
        self.monitor.show_state(
            status=self.player.error or text,
            elapsed=now - self.t0 if running else None,
            night_length=self.game.night_length if self.game else 1,
            cues=self.cues,
            watching=bool(self.watcher),
        )
        can_arm = bool(self.strategy and self.game.night_card)
        self.arm_button.setEnabled(can_arm and not self.watcher)
        self.start_button.setEnabled(bool(self.strategy))
        self.start_button.setText("Re-sync now" if running else "Start now")
        self.stop_button.setEnabled(running or bool(self.watcher))

    def command(self, line):
        name, _, sent = line.partition(" ")
        if name == "start":
            self.start(float(sent))
        elif name == "stop":
            self.stop()
        elif name == "show":
            self.show()
            self.raise_()
            self.activateWindow()

    def closeEvent(self, event):
        self._stop_all()
        super().closeEvent(event)


def listen(window):
    server = QLocalServer(window)
    server.setSocketOptions(QLocalServer.UserAccessOption)
    path = control.socket_path()
    if not server.listen(path):
        # run() only happens when nothing answered, so this file is a leftover.
        QLocalServer.removeServer(path)
        if not server.listen(path):
            print(f"Hotkeys unavailable: {server.errorString()}")

    def accept():
        while connection := server.nextPendingConnection():
            def read(connection=connection):
                while connection.canReadLine():
                    try:
                        window.command(bytes(connection.readLine()).decode().strip())
                    except ValueError:
                        pass
            connection.readyRead.connect(read)
            connection.disconnected.connect(connection.deleteLater)
            read()

    server.newConnection.connect(accept)


def run():
    app = QApplication(["fnaf-timer"])
    app.setDesktopFileName("fnaf-timer")
    theme.apply(app)
    settings = QSettings(
        os.environ.get("FNAF_TIMER_SETTINGS")
        or os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                        "fnaf-timer", "settings.ini"),
        QSettings.IniFormat)
    player = Player(os.environ.get("FNAF_TIMER_SINK"))
    window = Window(player, settings, *load_games())
    listen(window)
    window.show()
    try:
        return app.exec()
    finally:
        player.close()
