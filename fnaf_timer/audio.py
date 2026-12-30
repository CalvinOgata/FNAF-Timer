"""Plays cues through one continuous pw-cat stream.

Sounds are placed by sample position in a stream that never stops, so there is
no per-sound launch delay and nothing drifts over a night.
"""

import array
import bisect
import fcntl
import subprocess
import threading
import time

from .sounds import RATE, SOUNDS

BLOCK = 480  # 10 ms
PIPE_BYTES = 4096
RESYNC = 0.02  # correct the position once it is this many seconds off
LATE = 0.05  # skip sounds that are already this late
# Pipe plus PipeWire buffering, so cues are heard on time at offset 0.
OUTPUT_LATENCY = 0.06


class Player:
    def __init__(self, target=None):
        self.volume = 0.7
        self.offset = 0.0  # seconds; positive plays cues later
        self.error = None
        self._target = target
        self._lock = threading.Lock()
        self._events = []
        self._next = 0
        self._t0 = None
        self._origin = None
        self._oneshots = []
        self._closing = False
        self._process = None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def start(self, events, t0):
        """Play (seconds, sound) events, counted from monotonic time t0."""
        with self._lock:
            self._events = events
            self._next = 0
            self._t0 = t0
            self._origin = None

    def replace(self, events):
        """Swap the events of a running night without repeating sounds."""
        with self._lock:
            if self._t0 is None:
                return
            done = self._events[self._next - 1][0] if self._next else -1
            self._events = events
            self._next = bisect.bisect_right([t for t, _ in events], done)

    def stop(self):
        with self._lock:
            self._events, self._t0 = [], None

    def play(self, sound):
        with self._lock:
            self._oneshots.append(sound)

    def close(self):
        self._closing = True
        self._thread.join(timeout=1)
        if self._process and self._process.poll() is None:
            self._process.terminate()

    def _open(self):
        command = ["pw-cat", "--playback", "--raw", "--format=s16", "--channels=1",
                   f"--rate={RATE}", "--latency=20ms", "--media-role=Game"]
        if self._target:
            command.append(f"--target={self._target}")
        self._process = subprocess.Popen(command + ["-"], stdin=subprocess.PIPE, bufsize=0)
        fcntl.fcntl(self._process.stdin, fcntl.F_SETPIPE_SZ, PIPE_BYTES)

    def _run(self):
        while not self._closing:
            try:
                self._open()
                self.error = None
                self._stream()
            except OSError as e:
                self.error = f"Audio output failed: {e}"
                time.sleep(1)

    def _stream(self):
        written = 0
        lag = None  # smoothed difference between the clock and the stream position
        voices = []  # (first sample, sound, volume)
        started = time.monotonic()
        while not self._closing:
            now = time.monotonic()
            sample = now - written / RATE
            # Follow quickly while the buffers fill, then smooth out the jitter.
            lag = sample if lag is None or now - started < 0.5 else lag + (sample - lag) * 0.02
            with self._lock:
                voices += [(written, SOUNDS[s], self.volume) for s in self._oneshots]
                self._oneshots.clear()
                if self._t0 is not None:
                    origin = (self._t0 - lag) * RATE
                    if self._origin is None or abs(origin - self._origin) > RESYNC * RATE:
                        self._origin = origin
                    self._queue(written, voices)
            self._write(self._mix(written, voices))
            written += BLOCK
            voices = [v for v in voices if v[0] + len(v[1]) > written]

    def _queue(self, position, voices):
        base = self._origin + (self.offset - OUTPUT_LATENCY) * RATE
        while self._next < len(self._events):
            t, sound = self._events[self._next]
            at = round(base + t * RATE)
            if at >= position + BLOCK:
                break
            self._next += 1
            if at >= position - LATE * RATE:
                voices.append((max(at, position), SOUNDS[sound], self.volume))

    @staticmethod
    def _mix(position, voices):
        if not voices:
            return bytes(BLOCK * 2)
        out = [0.0] * BLOCK
        for first, sound, volume in voices:
            for i in range(max(0, first - position), min(BLOCK, first + len(sound) - position)):
                out[i] += sound[position + i - first] * volume
        return array.array("h", [int(max(-1, min(1, x)) * 32767) for x in out]).tobytes()

    def _write(self, data):
        view = memoryview(data)
        while view:
            view = view[self._process.stdin.write(view):]
