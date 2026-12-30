"""The night clock and the lookahead scheduler.

A thread wakes every TICK and hands the player every sound due up to LOOKAHEAD
from now. The exact timing is the player's job, so a late wake-up is harmless.
"""

import threading
import time

from . import timeline
from .timeline import US, us

TICK = 0.025
LOOKAHEAD = 0.1  # on top of the player's own output latency
TAIL = 0.6  # keep a finished clock this long, so its last cue can sound and show


class _Track:
    """One running clock: the night, or a countdown since its key press."""

    def __init__(self, tag, start):
        self.tag = tag
        self.start = start  # on the monotonic clock
        self.held = None  # seconds elapsed, while paused
        self.cursor = 0  # everything before this has been scheduled

    def elapsed(self, now):
        return self.held if self.held is not None else now - self.start


class Engine:
    def __init__(self, player, clock=time.monotonic):
        self._player = player
        self._clock = clock
        self._lock = threading.RLock()
        self._setup = None
        self._offset = 0  # microseconds
        self._night = None
        self._countdowns = {}
        self._closed = threading.Event()

    def run(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def close(self):
        self._closed.set()

    def _loop(self):
        while not self._closed.wait(TICK):
            self.tick()

    # Settings. All can change mid-night without repeating a sound.

    def load(self, setup):
        """Switch strategy, which stops everything."""
        with self._lock:
            self.reset()
            self._setup = setup

    def update(self, setup):
        """Apply changed choices to the current strategy."""
        with self._lock:
            self._setup = setup
            for id in set(self._countdowns) - setup.enabled:
                self._player.cancel(self._countdowns.pop(id).tag)

    def set_offset(self, milliseconds):
        with self._lock:
            self._offset = milliseconds * 1000

    # Controls

    def start(self, when=None):
        """Start the night at 0:00, or re-sync it if it is running."""
        with self._lock:
            if self._setup:
                self._player.cancel("night")
                self._night = _Track("night", self._clock() if when is None else when)

    def toggle_pause(self, when=None):
        with self._lock:
            now = self._clock() if when is None else when
            if not self._night:
                return
            pausing = self._night.held is None
            for track in (self._night, *self._countdowns.values()):
                if pausing and track.held is None:
                    track.held = now - track.start
                    # Sounds taken back here are scheduled again on resume.
                    track.cursor = min([track.cursor, *self._player.cancel(track.tag)])
                elif not pausing and track.held is not None:
                    track.start, track.held = now - track.held, None

    def reset(self):
        with self._lock:
            for track in (self._night, *self._countdowns.values()):
                if track:
                    self._player.cancel(track.tag)
            self._night = None
            self._countdowns = {}

    def trigger(self, id, when=None):
        """Start or restart a countdown. Works before the night starts, too."""
        with self._lock:
            if not self._setup or id not in self._setup.enabled or self.paused:
                return
            if any(c.id == id for c in self._setup.preset.countdowns):
                tag = f"countdown {id}"
                self._player.cancel(tag)
                self._countdowns[id] = _Track(tag, self._clock() if when is None else when)

    # State

    @property
    def running(self):
        return self._night is not None

    @property
    def paused(self):
        night = self._night
        return night is not None and night.held is not None

    def elapsed(self):
        """Seconds into the night, or None."""
        night = self._night
        return night and max(0.0, night.elapsed(self._clock()))

    def countdown_elapsed(self, id):
        """Seconds since the key press, or None if it is not running."""
        track = self._countdowns.get(id)
        return track and max(0.0, track.elapsed(self._clock()))

    def countdown_left(self, countdown):
        """Seconds left, or None if it is not running."""
        elapsed = self.countdown_elapsed(countdown.id)
        return None if elapsed is None else max(0.0, countdown.duration - elapsed)

    # Scheduling

    def tick(self):
        with self._lock:
            now = self._clock()
            setup = self._setup
            if self._night:
                self._schedule(self._night, now, self._offset,
                               lambda a, b: timeline.night_events(setup, a, b))
                end = setup.preset.duration + max(0, self._offset) / US + TAIL
                if self._night.elapsed(now) > end:
                    self._night = None
            for countdown in setup.preset.countdowns if setup else ():
                track = self._countdowns.get(countdown.id)
                if track:
                    # Counted from a key press, so the night's offset doesn't apply.
                    self._schedule(track, now, 0, lambda a, b, c=countdown:
                                   timeline.countdown_events(c, setup, a, b))
                    if track.elapsed(now) > countdown.duration + TAIL:
                        del self._countdowns[countdown.id]

    def _schedule(self, track, now, offset, events):
        if track.held is not None:
            return
        horizon = us(now - track.start + LOOKAHEAD + self._player.latency) - offset
        # The cursor only moves forward, so moving the offset can't repeat a cue.
        if horizon <= track.cursor:
            return
        for event in events(track.cursor, horizon):
            when = track.start + (event.at + offset) / US
            self._player.play_at(when, event.sound, track.tag, event.at)
        track.cursor = horizon
