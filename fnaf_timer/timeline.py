"""Works out which sounds fall in a span of time. No clock, audio or GUI here.

Times are whole microseconds. Asking for touching spans [a, b), [b, c) ... gives
every event exactly once, with no rounding to drift or fire twice.
"""

from dataclasses import dataclass, replace

from .presets import Preset

US = 1_000_000


def us(seconds):
    return round(seconds * US)


@dataclass(frozen=True)
class Setup:
    """A preset with the user's choices applied."""

    preset: Preset
    enabled: frozenset[str]  # ids of the loops and countdowns in use
    leads: tuple[float, ...]  # seconds before a cue
    lead_sound: str

    def with_enabled(self, id, on):
        return replace(self, enabled=self.enabled | {id} if on else self.enabled - {id})


@dataclass(frozen=True)
class Event:
    at: int
    lead: bool
    sound: str


def _loop_fires(loop, cue, a, b):
    """Loop fire times in [a, b). They follow the night clock, not loop.start."""
    period, at = us(loop.period), us(cue.at)
    low, high = max(a, us(loop.start)), min(b, us(loop.end) + 1)
    first = at + -((at - low) // period) * period
    return range(first, high, period)


def _night_sources(setup):
    """(cue, function giving its fire times in a span) for everything in use."""
    for loop in setup.preset.loops:
        if loop.id in setup.enabled:
            for cue in loop.cues:
                yield cue, lambda a, b, loop=loop, cue=cue: _loop_fires(loop, cue, a, b)
    yield from _fixed(setup.preset.one_shots)


def _fixed(cues):
    for cue in cues:
        yield cue, lambda a, b, at=us(cue.at): (at,) if a <= at < b else ()


def _events(sources, setup, a, b):
    cues, leads = set(), set()
    for cue, fires in sources:
        cues.update(Event(t, False, cue.sound) for t in fires(a, b))
        if cue.lead_in:
            for lead in map(us, setup.leads):
                leads.update(Event(t - lead, True, setup.lead_sound)
                             for t in fires(a + lead, b + lead) if t >= lead)
    # A pre-click under a real cue would only blur it.
    busy = {e.at for e in cues}
    return sorted(cues | {e for e in leads if e.at not in busy}, key=lambda e: (e.at, e.sound))


def night_events(setup, a, b):
    """Loop and one-shot sounds in [a, b), with their pre-clicks."""
    return _events(_night_sources(setup), setup, a, b)


def countdown_events(countdown, setup, a, b):
    """Sounds in [a, b) after the countdown's key press."""
    return _events(_fixed(countdown.cues), setup, a, b)


def _next(sources, now, end):
    upcoming = []
    for cue, fires in sources:
        for t in fires(now + 1, end):
            upcoming.append((t, cue))
            break
    first = min((t for t, _ in upcoming), default=None)
    return upcoming and (first, [cue for t, cue in upcoming if t == first]) or None


def _last(sources, now):
    past = [(t[-1], cue) for t, cue in ((fires(0, now + 1), cue) for cue, fires in sources) if t]
    latest = max((t for t, _ in past), default=None)
    return past and (latest, [cue for t, cue in past if t == latest]) or None


def next_cues(setup, now):
    """(time, cues) of the next moment something fires, or None."""
    return _next(_night_sources(setup), now, us(setup.preset.duration) + 1)


def last_cues(setup, now):
    """(time, cues) of the most recent moment something fired, or None."""
    return _last(_night_sources(setup), now)


def next_fixed(cues, now):
    """Like next_cues, for a countdown's cues."""
    return _next(_fixed(cues), now, max((us(c.at) for c in cues), default=0) + 1)


def last_fixed(cues, now):
    return _last(_fixed(cues), now)
