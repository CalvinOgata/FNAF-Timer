"""The window."""

import os
from dataclasses import replace

from PySide6.QtCore import QObject, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtNetwork import QLocalServer
from PySide6.QtWidgets import (
    QApplication, QComboBox, QHBoxLayout, QLabel, QPushButton, QSlider,
    QTabWidget, QVBoxLayout, QWidget,
)

from . import control, presets, theme, timeline
from .audio import Player
from .detector import Watcher
from .engine import Engine
from .hotkeys import Hotkeys
from .mini import Mini
from .monitor import Monitor
from .panels import CountdownBar, HotkeyPanel, LeadInPanel, SoundPanel, StrategyPanel
from .status import snapshot
from .timeline import US, Setup, us

# action: (label, default key, command)
ACTIONS = {
    "start": ("Start / re-sync", "Meta+F7", ["start"]),
    "reset": ("Reset", "Meta+F8", ["reset"]),
    "pause": ("Pause / resume", "Meta+F9", ["pause"]),
    "earlier": ("Offset 10 ms earlier", "Meta+F10", ["nudge", "-10"]),
    "later": ("Offset 10 ms later", "Meta+F11", ["nudge", "10"]),
    "mini": ("Mini widget on / off", "Meta+F12", ["mini"]),
}


class WatchSignals(QObject):
    """Carries results from the detector thread to the window."""

    started = Signal(object, float)  # watch token, monotonic time
    status = Signal(object, str)


def loudness(percent):
    return (percent / 100) ** 2  # closer to how loudness is heard


class Window(QWidget):
    def __init__(self, player, engine, hotkeys, settings, config, cards, errors=()):
        super().__init__()
        self.setWindowTitle("FNAF Timer")
        self.player = player
        self.engine = engine
        self.hotkeys = hotkeys
        self.settings = settings
        self.config = config
        self.cards = cards
        self.setup = None
        self.mini = None  # created when first used
        self.countdown_bars = []
        self.shortcuts = []
        self.was_live = None
        self.watcher = None
        self.watch_token = None
        self.watch_status = ""
        self.signals = WatchSignals()
        self.signals.started.connect(self._night_started)
        self.signals.status.connect(self._watch_status)
        self._migrate()
        self._build(errors)
        self.resize(620, 670)

        self.volume.setValue(self._int("volume", 70, 0, 100))
        self._volume_changed(self.volume.value())
        self.offset.setValue(self._int("offset", config.offset_ms,
                                       -presets.MAX_OFFSET_MS, presets.MAX_OFFSET_MS))
        self._offset_changed(self.offset.value())
        # Headings in the list have no id, so they never match.
        ids = [self.preset_box.itemData(i) for i in range(self.preset_box.count())]
        saved = settings.value("preset")
        first = next((id for id in ids if id), None)
        self.preset_box.setCurrentIndex(ids.index(saved if saved and saved in ids else first)
                                        if first else -1)
        self.preset_box.currentIndexChanged.connect(self._preset_changed)
        self._preset_changed()

        self.timer = QTimer(self, interval=40)
        self.timer.timeout.connect(self._refresh)
        self.timer.start()

    def _build(self, errors):
        config = self.config
        self.monitor = Monitor()
        self.arm_button = QPushButton("Arm")
        self.arm_button.setToolTip("Start automatically when the night begins")
        self.start_button = QPushButton("Start")
        self.pause_button = QPushButton("Pause")
        self.reset_button = QPushButton("Reset")
        self.reset_button.setObjectName("stop")
        self.arm_button.clicked.connect(self.arm)
        self.start_button.clicked.connect(lambda: self.start())
        self.pause_button.clicked.connect(lambda: self.engine.toggle_pause())
        self.reset_button.clicked.connect(self.reset)
        self.mini_button = QPushButton("Mini")
        self.mini_button.setToolTip("Shrink to a small widget that stays on top of the game")
        self.mini_button.clicked.connect(self.toggle_mini)
        buttons = QHBoxLayout()
        for button in (self.arm_button, self.start_button, self.pause_button, self.reset_button,
                       self.mini_button):
            buttons.addWidget(button, 1)

        self.preset_box = QComboBox()
        self.preset_box.setAccessibleName("Strategy")
        for game in dict.fromkeys(p.game for p in config.presets):
            self.preset_box.addItem(f"-- {game} --")
            self.preset_box.model().item(self.preset_box.count() - 1).setEnabled(False)
            for preset in config.presets:
                if preset.game == game:
                    self.preset_box.addItem(f"{game}: {preset.name}", preset.id)
        self.bars = QVBoxLayout()

        self.strategy_panel = StrategyPanel()
        self.strategy_panel.toggled.connect(self._toggled)
        self.lead_panel = LeadInPanel(config.leads)
        self.lead_panel.changed.connect(self._leads_changed)
        volumes = {name: self._int(f"sounds/{name}", 100, 0, 100) for name in config.bank}
        for name, value in volumes.items():
            self.player.volumes[name] = loudness(value)
        self.sound_panel = SoundPanel(config.bank, volumes)
        self.sound_panel.preview.connect(self.player.play)
        self.sound_panel.volume.connect(self._sound_volume_changed)
        self.hotkey_panel = HotkeyPanel()
        self.hotkey_panel.changed.connect(self._hotkey_changed)
        tabs = self.tabs = QTabWidget()
        tabs.setMinimumHeight(200)
        for panel, title in ((self.strategy_panel, "Strategy"), (self.lead_panel, "Pre-clicks"),
                             (self.sound_panel, "Sounds"), (self.hotkey_panel, "Hotkeys")):
            tabs.addTab(panel, title)

        self.volume = QSlider(Qt.Horizontal, minimum=0, maximum=100)
        self.volume.setAccessibleName("Volume")
        self.volume.valueChanged.connect(self._volume_changed)
        self.offset = QSlider(Qt.Horizontal, minimum=-presets.MAX_OFFSET_MS,
                              maximum=presets.MAX_OFFSET_MS, singleStep=10, pageStep=50)
        self.offset.setAccessibleName("Timing offset")
        self.offset.setToolTip("Left plays cues earlier, right later")
        self.offset.valueChanged.connect(self._offset_changed)
        self.offset_value = QPushButton()
        self.offset_value.setObjectName("small")
        self.offset_value.setFixedWidth(86)
        self.offset_value.setToolTip("Reset the offset to 0")
        self.offset_value.clicked.connect(lambda: self.offset.setValue(0))
        loud = QHBoxLayout()
        loud.addWidget(QLabel("Volume"))
        loud.addWidget(self.volume, 1)
        tuning = QHBoxLayout()
        tuning.addWidget(QLabel("Offset"))
        for step in (-50, -10):
            tuning.addWidget(self._nudge_button(step))
        tuning.addWidget(self.offset, 1)
        for step in (10, 50):
            tuning.addWidget(self._nudge_button(step))
        tuning.addWidget(self.offset_value)

        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.addWidget(self.monitor, 3)
        layout.addLayout(self.bars)
        layout.addLayout(buttons)
        layout.addWidget(self.preset_box)
        layout.addWidget(tabs, 2)
        layout.addLayout(tuning)
        layout.addLayout(loud)
        if errors:
            label = QLabel("Skipped: " + "\n".join(errors), wordWrap=True)
            label.setObjectName("problem")
            layout.addWidget(label)

    def _nudge_button(self, step):
        button = QPushButton(f"{step:+}")
        button.setObjectName("small")
        button.setToolTip(f"Move the offset by {step:+} ms")
        button.clicked.connect(lambda: self.nudge(step))
        return button

    # Settings

    def _int(self, key, default, low, high):
        try:
            return max(low, min(high, int(self.settings.value(key, default))))
        except (TypeError, ValueError):
            return default

    def _migrate(self):
        """Carry the tick pattern over from the version before presets.json."""
        old = self.settings.value("ticks/fnaf2/minus3/Flash Foxy")
        new = "leads/fnaf2_minus3_traditional"
        if old is not None and not self.settings.contains(new):
            self.settings.setValue(new, old)
        for key in ("ticks", "game", "strategy"):
            self.settings.remove(key)

    def _saved_setup(self, preset):
        enabled = {
            item.id for item in preset.loops + preset.countdowns
            if self.settings.value(f"enabled/{preset.id}/{item.id}", item.enabled, type=bool)
        }
        leads = self.config.leads
        saved = self.settings.value(f"leads/{preset.id}")
        if saved is not None:
            try:
                # Stored as "2 1" because commas turn into lists in settings files.
                leads = tuple(n for n in map(float, str(saved).split())
                              if 0 < n <= presets.MAX_LEAD)
            except ValueError:
                pass
        return Setup(preset, frozenset(enabled), leads, self.config.lead_sound)

    def _preset_changed(self):
        self._disarm()
        id = self.preset_box.currentData()
        preset = next((p for p in self.config.presets if p.id == id), None)
        if not preset:
            return
        self.settings.setValue("preset", id)
        self.setup = self._saved_setup(preset)
        self.engine.load(self.setup)
        self.strategy_panel.show_setup(self.setup)
        self.lead_panel.show_leads(self.setup.leads)
        self._show_hotkeys()
        self._show_countdowns()
        self._refresh()

    def _toggled(self, id, on):
        self.settings.setValue(f"enabled/{self.setup.preset.id}/{id}", on)
        self.setup = self.setup.with_enabled(id, on)
        self.engine.update(self.setup)
        if any(c.id == id for c in self.setup.preset.countdowns):
            self._show_countdowns()
            self._bind_keys()

    def _leads_changed(self, leads):
        self.settings.setValue(f"leads/{self.setup.preset.id}", " ".join(f"{n:g}" for n in leads))
        self.setup = replace(self.setup, leads=leads)
        self.engine.update(self.setup)

    def _volume_changed(self, value):
        self.player.volume = loudness(value)
        self.settings.setValue("volume", value)

    def _sound_volume_changed(self, name, value):
        self.player.volumes[name] = loudness(value)
        self.settings.setValue(f"sounds/{name}", value)

    def _offset_changed(self, value):
        self.engine.set_offset(value)
        self.offset_value.setText(f"{value:+} ms" if value else "0 ms")
        self.settings.setValue("offset", value)

    def nudge(self, step):
        self.offset.setValue(self.offset.value() + step)

    # Hotkeys

    def _countdown_action(self, countdown):
        return f"{self.setup.preset.id}/{countdown.id}"

    def _key(self, action, default):
        return self.settings.value(f"hotkeys/{action}", default) or ""

    def _keys(self):
        """(action, label, key, command) for every action in this strategy."""
        for action, (label, default, command) in ACTIONS.items():
            yield action, label, self._key(action, default), command
        for c in self.setup.preset.countdowns:
            action = self._countdown_action(c)
            yield action, c.label, self._key(action, c.hotkey), ["countdown", c.id]

    def _show_hotkeys(self):
        self.hotkey_panel.show_keys(
            [(action, label, key) for action, label, key, _ in self._keys()],
            "These work while the game has focus. Countdown keys are only active while a "
            "night is running or armed, and the game still receives them. Meta is the Super key."
            if self.hotkeys.available else
            "Hyprland was not found, so these only work while this window has focus.")
        self._bind_keys()

    def _hotkey_changed(self, action, sequence):
        if self._key(action, dict((a, k) for a, _, k, _ in self._keys())[action]) == sequence:
            return
        self.settings.setValue(f"hotkeys/{action}", sequence)
        self._show_countdowns()
        self._bind_keys()

    def _bind_keys(self):
        """Hyprland handles the keys, except countdown keys outside a night."""
        live = self.was_live = self.engine.running or bool(self.watcher)
        for shortcut in self.shortcuts:
            shortcut.setEnabled(False)
            shortcut.deleteLater()
        self.shortcuts, outside, used, problems = [], [], set(), []
        for action, label, key, command in self._keys():
            countdown = command[0] == "countdown"
            if not key or (countdown and command[1] not in self.setup.enabled):
                continue
            if key in used:
                problems.append(f"{key} is used twice")
                continue
            used.add(key)
            if self.hotkeys.available and (live or not countdown):
                outside.append((key, command, label))
            else:
                shortcut = QShortcut(QKeySequence(key), self)
                shortcut.setAutoRepeat(False)
                shortcut.activated.connect(lambda command=command: self.run_command(command))
                self.shortcuts.append(shortcut)
        problems += self.hotkeys.set(outside)
        self.hotkey_panel.problem.setText("\n".join(problems))

    def _show_countdowns(self):
        for bar in self.countdown_bars:
            bar.hide()
            bar.deleteLater()
        self.countdown_bars = []
        for c in self.setup.preset.countdowns:
            if c.id in self.setup.enabled:
                bar = CountdownBar(c, self._key(self._countdown_action(c), c.hotkey))
                bar.pressed.connect(lambda id: self.engine.trigger(id))
                self.bars.addWidget(bar)
                self.countdown_bars.append(bar)

    # Controls

    def arm(self):
        card = self.setup and self.cards.get(self.setup.preset.game)
        if self.watcher or not card:
            return
        token = self.watch_token = object()
        self.watch_status = "Watching for the night to start"
        self.watcher = Watcher(
            card,
            lambda t: self.signals.started.emit(token, t),
            lambda s: self.signals.status.emit(token, s),
        )
        self._refresh()

    def _disarm(self):
        if self.watcher:
            self.watcher.close()
        self.watcher = self.watch_token = None

    def _night_started(self, token, t0):
        if token is self.watch_token:
            self.start(t0)

    def _watch_status(self, token, text):
        if token is self.watch_token:
            self.watch_status = text

    def start(self, when=None):
        self.engine.start(when)
        self._refresh()

    def reset(self):
        """Stops the cues; if none are running, stops watching too."""
        if not self.engine.running:
            self._disarm()
        self.engine.reset()
        self._refresh()

    def toggle_mini(self):
        if self.mini and self.mini.visible:
            self._expand()
            return
        if not self.mini:
            try:
                saved = self.settings.value("mini")
                position = tuple(int(n) for n in saved.split()) if saved else None
                position = position if position and len(position) == 2 else None
            except (AttributeError, ValueError):
                position = None
            self.mini = Mini(position)
            self.mini.expand.connect(self._expand)
            self.mini.moved.connect(
                lambda left, top: self.settings.setValue("mini", f"{left} {top}"))
        self.mini.show(self.screen())
        self._show_mini_status()
        self.hide()

    def _expand(self):
        self.show()
        self.raise_()
        self.activateWindow()
        if self.mini:
            self.mini.hide()

    def _show_mini_status(self):
        if self.setup:
            card = self.cards.get(self.setup.preset.game)
            self.mini.show_status(
                snapshot(self.engine, self.setup, self.offset.value(), bool(self.watcher)),
                card.region if card else None)

    def run_command(self, command, when=None):
        match command:
            case ["start"]:
                self.start(when)
            case ["pause"]:
                self.engine.toggle_pause(when)
            case ["reset" | "stop"]:
                self.reset()
            case ["nudge", step]:
                self.nudge(int(step))
            case ["countdown", id]:
                self.engine.trigger(id, when)
            case ["mini"]:
                self.toggle_mini()
            case ["show"]:
                self._expand()

    def _refresh(self):
        elapsed = self.engine.elapsed()
        running, paused = elapsed is not None, self.engine.paused
        coming = last = None
        if running:
            # Follow the cues as they are heard, with the offset applied.
            heard = us(elapsed) - self.offset.value() * 1000
            coming = timeline.next_cues(self.setup, heard)
            last = timeline.last_cues(self.setup, heard)
        text = "Paused" if paused else "Running" if running else "Idle"
        if self.watcher:
            text = f"{text} - {self.watch_status}" if running else self.watch_status
        self.monitor.show_state(
            status=self.player.error or text,
            elapsed=min(elapsed, self.setup.preset.duration) if running else None,
            night_length=self.setup.preset.duration if self.setup else 1,
            left=(coming[0] - heard) / US if coming else None,
            since=(heard - last[0]) / US if last else None,
            actions=[c.action.upper() for c in coming[1]] if coming else [],
            watching=bool(self.watcher),
        )
        for bar in self.countdown_bars:
            bar.show_left(self.engine.countdown_left(bar.countdown))
        if self.mini and self.mini.visible:
            self._show_mini_status()
        ready = self.setup is not None
        self.arm_button.setEnabled(ready and self.setup.preset.game in self.cards
                                   and not self.watcher)
        self.start_button.setEnabled(ready)
        self.start_button.setText("Re-sync" if running else "Start")
        self.pause_button.setEnabled(running)
        self.pause_button.setText("Resume" if paused else "Pause")
        self.reset_button.setEnabled(running or bool(self.watcher))
        if ready and self.was_live != (running or bool(self.watcher)):
            self._bind_keys()

    def closeEvent(self, event):
        self._disarm()
        self.engine.reset()
        self.hotkeys.clear()
        super().closeEvent(event)
        QApplication.quit()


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
                    sent, *command = bytes(connection.readLine()).decode().split()
                    try:
                        window.run_command(command, float(sent))
                    except ValueError:
                        pass
            connection.readyRead.connect(read)
            connection.disconnected.connect(connection.deleteLater)
            read()

    server.newConnection.connect(accept)


def run():
    try:
        config, errors = presets.load()
        cards = presets.load_cards()
    except presets.PresetError as e:
        return f"FNAF Timer can't start. {e}"
    app = QApplication(["fnaf-timer"])
    app.setDesktopFileName("fnaf-timer")
    app.setQuitOnLastWindowClosed(False)  # the window hides while the mini widget is up
    theme.apply(app)
    settings = QSettings(
        os.environ.get("FNAF_TIMER_SETTINGS")
        or os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                        "fnaf-timer", "settings.ini"),
        QSettings.IniFormat)
    player = Player(config.bank, os.environ.get("FNAF_TIMER_SINK"))
    engine = Engine(player)
    engine.run()
    window = Window(player, engine, Hotkeys(), settings, config, cards, errors)
    listen(window)
    window.show()
    try:
        return app.exec()
    finally:
        engine.close()
        player.close()
