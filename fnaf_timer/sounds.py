"""Synthesises the audio bank, as lists of samples between -1 and 1."""

import math

RATE = 48000
ATTACK = 0.002  # short fades, so sounds start and end without a pop
RELEASE = 0.005
DECAY = 3.0  # how far a sound dies away over its length


def _harmonics(waveform, freq):
    """(multiple, level) pairs. Built from sines so high pitches don't alias."""
    if waveform == "sine":
        return [(1, 1.0)]
    top = max(1, int(16000 // freq))
    if waveform == "sawtooth":
        return [(n, 2 / math.pi * (-1) ** (n + 1) / n) for n in range(1, top + 1)]
    odd = range(1, top + 1, 2)
    if waveform == "square":
        return [(n, 4 / math.pi / n) for n in odd]
    return [(n, 8 / math.pi ** 2 * (-1) ** ((n - 1) // 2) / n ** 2) for n in odd]


def synthesise(tone):
    count = round(RATE * tone.duration)
    harmonics = _harmonics(tone.waveform, tone.freq)
    out = []
    for i in range(count):
        t = i / RATE
        envelope = (min(1, t / ATTACK) * min(1, (tone.duration - t) / RELEASE)
                    * math.exp(-DECAY * t / tone.duration))
        phase = 2 * math.pi * tone.freq * t
        out.append(tone.gain * envelope * sum(g * math.sin(n * phase) for n, g in harmonics))
    return out
