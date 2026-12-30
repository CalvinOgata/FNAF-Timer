"""Generated cue sounds, as lists of samples between -1 and 1."""

import math

RATE = 48000


def _tone(partials, seconds, decay, level):
    n = int(RATE * seconds)
    attack = RATE * 0.002
    total = sum(gain for _, gain in partials)
    out = []
    for i in range(n):
        t = i / RATE
        envelope = min(1, i / attack) * math.exp(-t * decay) * min(1, (n - i) / attack)
        wave = sum(gain * math.sin(2 * math.pi * freq * t) for freq, gain in partials)
        out.append(level * envelope * wave / total)
    return out


SOUNDS = {
    "tick": _tone([(900, 1)], 0.05, 70, 0.35),
    "ping": _tone([(1760, 1), (3520, 0.4)], 0.35, 11, 0.9),
    "bell": _tone([(1175, 1), (2820, 0.5)], 0.45, 8, 0.9),
    "low": _tone([(440, 1), (880, 0.6)], 0.30, 11, 0.9),
}
