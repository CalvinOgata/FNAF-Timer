"""Spots the start of a night by watching the screen for the night card."""

import json
import subprocess
import threading
import time

DARK = 40
BRIGHT = 180
INTERVAL = 0.15  # seconds between captures

_CLASSES = bytes(0 if v <= DARK else 2 if v >= BRIGHT else 1 for v in range(256))


def parse_ppm(data):
    """Pixel bytes of a binary PPM image."""
    fields = data.split(maxsplit=3)
    if len(fields) < 4 or fields[0] != b"P6":
        raise ValueError("not a PPM image")
    size = int(fields[1]) * int(fields[2]) * 3
    pixels = data[-size:]
    if size == 0 or len(pixels) != size:
        raise ValueError("incomplete image")
    return pixels


def measure(pixels):
    """(dark share, bright share) of the image."""
    classes = pixels.translate(_CLASSES)
    return classes.count(0) / len(classes), classes.count(2) / len(classes)


def is_card(card, dark, bright):
    return dark >= card.min_dark and card.min_bright <= bright <= card.max_bright


class NightStart:
    """Reports the moment the card disappears, after it was shown steadily."""

    def __init__(self, captures):
        self._needed = captures
        self._seen = 0
        self._last = 0.0

    @property
    def ready(self):
        return self._seen >= self._needed

    def reset(self):
        self._seen = 0

    def update(self, matches, when):
        """Returns the night's start time, or None."""
        if matches:
            self._seen += 1
            self._last = when
            return None
        started = (self._last + when) / 2 if self.ready else None
        self._seen = 0
        return started


def game_window(window_class):
    """(x, y, width, height) of the game if it has focus, else None."""
    result = subprocess.run(["hyprctl", "-j", "activewindow"], capture_output=True, timeout=2)
    try:
        window = json.loads(result.stdout)
    except ValueError:
        return None
    if window.get("class", "").lower() != window_class.lower():
        return None
    return *window["at"], *window["size"]


def capture(window, region):
    """PPM image of a region given as fractions of the window."""
    x, y, w, h = window
    rx, ry, rw, rh = region
    geometry = f"{round(x + rx * w)},{round(y + ry * h)} {round(rw * w)}x{round(rh * h)}"
    command = ["grim", "-s", "0.5", "-t", "ppm", "-g", geometry, "-"]
    result = subprocess.run(command, capture_output=True, timeout=2)
    if result.returncode:
        raise OSError(result.stderr.decode(errors="replace").strip() or "grim failed")
    return result.stdout


class Watcher:
    """Runs detection in a thread until closed."""

    def __init__(self, card, on_start, on_status):
        self._card = card
        self._on_start = on_start
        self._on_status = on_status
        self._done = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def close(self):
        self._done.set()

    def _run(self):
        night = NightStart(self._card.captures)
        while not self._done.is_set():
            status, started = self._check(night)
            if self._done.is_set():
                return
            self._on_status(status)
            if started is not None:
                self._on_start(started)
            self._done.wait(INTERVAL)

    def _check(self, night):
        try:
            window = game_window(self._card.window_class)
            if window is None:
                night.reset()
                return "Waiting for the game window", None
            before = time.monotonic()
            image = capture(window, self._card.region)
            when = (before + time.monotonic()) / 2
            started = night.update(is_card(self._card, *measure(parse_ppm(image))), when)
        except (OSError, ValueError, subprocess.TimeoutExpired) as e:
            night.reset()
            return f"Screen capture failed: {e}", None
        return "Night card found" if night.ready else "Watching for the night to start", started
