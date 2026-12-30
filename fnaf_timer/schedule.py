"""Turns cues into a list of sounds and times. Times are seconds into the night."""

import math


def hits(cue, length):
    """Hit times of one cue, up to but not including the end of the night."""
    count = max(0, math.ceil((length - cue.first) / cue.every))
    # Multiplying, rather than adding repeatedly, keeps errors from building up.
    return [cue.first + i * cue.every for i in range(count)]


def sounds(cues, length):
    """Sorted (time, sound name) for every tick and hit in the night."""
    events = []
    for cue in cues:
        for t in hits(cue, length):
            events.append((t, cue.sound))
            events += [(t - lead, "tick") for lead in cue.count_in if t >= lead]
    return sorted(events)


def every_second(cue):
    """Count-in that ticks each second between two hits."""
    return tuple(float(n) for n in range(math.ceil(cue.every) - 1, 0, -1))


def next_hit(cues, now, length):
    """(time, cue) of the next hit after now, or None."""
    upcoming = ((t, i) for i, cue in enumerate(cues) for t in hits(cue, length) if t > now)
    best = min(upcoming, default=None)
    return best and (best[0], cues[best[1]])
