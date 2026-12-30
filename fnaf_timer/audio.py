"""Plays sounds at exact times through one continuous pw-cat stream.

Sounds are placed by sample position in a stream that never stops, so there is
no per-sound launch delay and nothing drifts over a night.
"""

import array
import fcntl
import subprocess
import threading
import time

from .sounds import RATE, synthesise

BLOCK = 480  # 10 ms
PIPE_BYTES = 4096
# Pipe plus PipeWire buffering, so sounds are heard on time at offset 0.
OUTPUT_LATENCY = 0.06
# Skip sounds later than this. Covers a cue right at a key press.
LATE = OUTPUT_LATENCY + 0.05


class Player:
    latency = OUTPUT_LATENCY

    def __init__(self, bank, target=None):
        self.volume = 0.5
        self.volumes = {}  # per sound, 0 to 1
        self.error = None
        self._sounds = {name: synthesise(tone) for name, tone in bank.items()}
        self._target = target
        self._lock = threading.Lock()
        self._pending = []  # (monotonic time or None for now, sound, tag, key)
        self._closing = False
        self._process = None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def play_at(self, when, sound, tag=None, key=None):
        with self._lock:
            self._pending.append((when, sound, tag, key))

    def play(self, sound):
        self.play_at(None, sound)

    def cancel(self, tag):
        """Take back sounds that have not begun. Returns their keys."""
        with self._lock:
            keys = [p[3] for p in self._pending if p[2] == tag]
            self._pending = [p for p in self._pending if p[2] != tag]
        return keys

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
        voices = []  # (first sample, samples, volume)
        started = time.monotonic()
        while not self._closing:
            now = time.monotonic()
            sample = now - written / RATE
            # Follow quickly while the buffers fill, then smooth out the jitter.
            lag = sample if lag is None or now - started < 0.5 else lag + (sample - lag) * 0.02
            voices += self._due(written, lag)
            self._write(self._mix(written, voices))
            written += BLOCK
            voices = [v for v in voices if v[0] + len(v[1]) > written]

    def _due(self, position, lag):
        """Pending sounds that begin in the block at position."""
        due, later = [], []
        with self._lock:
            for item in self._pending:
                when, sound, _, _ = item
                at = position if when is None else round((when - OUTPUT_LATENCY - lag) * RATE)
                if at >= position + BLOCK:
                    later.append(item)
                elif at >= position - LATE * RATE:
                    volume = self.volume * self.volumes.get(sound, 1.0)
                    due.append((max(at, position), self._sounds[sound], volume))
            self._pending = later
        return due

    @staticmethod
    def _mix(position, voices):
        if not voices:
            return bytes(BLOCK * 2)
        out = [0.0] * BLOCK
        for first, samples, volume in voices:
            for i in range(max(0, first - position), min(BLOCK, first + len(samples) - position)):
                out[i] += samples[position + i - first] * volume
        return array.array("h", [int(max(-1, min(1, x)) * 32767) for x in out]).tobytes()

    def _write(self, data):
        view = memoryview(data)
        while view:
            view = view[self._process.stdin.write(view):]
