"""What the mini widget shows right now, worked out from the clocks."""

from dataclasses import dataclass

from . import timeline
from .timeline import US, us

FLASH = 0.5  # seconds a cue stays lit
TICK = 0.12  # seconds a pre-click stays lit


@dataclass(frozen=True)
class Status:
    elapsed: float | None  # seconds into the night, None when stopped
    paused: bool
    watching: bool
    left: float | None  # seconds to the next cue
    actions: tuple[str, ...]  # what to do then
    flash: float  # 1 when a cue has just sounded, fading to 0
    flash_actions: tuple[str, ...]
    flash_sound: str | None
    tick: bool  # a pre-click is sounding


def snapshot(engine, setup, offset_ms, watching=False):
    """Combines the night and every running countdown."""
    # (now in microseconds, next cues, function giving the sounds in a span, cues just heard)
    elapsed = engine.elapsed()
    clocks = []
    if elapsed is not None:
        # Follow the cues as they are heard, with the offset applied.
        now = us(elapsed) - offset_ms * 1000
        clocks.append((now, timeline.next_cues(setup, now), timeline.last_cues(setup, now),
                       lambda a, b: timeline.night_events(setup, a, b)))
    for countdown in setup.preset.countdowns:
        seconds = engine.countdown_elapsed(countdown.id)
        if seconds is not None:
            now = us(seconds)
            clocks.append((now, timeline.next_fixed(countdown.cues, now),
                           timeline.last_fixed(countdown.cues, now),
                           lambda a, b, c=countdown: timeline.countdown_events(c, setup, a, b)))

    upcoming = min(((n[0] - now, n[1]) for now, n, _, _ in clocks if n),
                   key=lambda n: n[0], default=None)
    recent = min(((now - r[0], r[1]) for now, _, r, _ in clocks if r),
                 key=lambda r: r[0], default=None)
    paused = engine.paused
    flash = max(0.0, 1 - recent[0] / US / FLASH) if recent and not paused else 0.0
    return Status(
        elapsed=elapsed,
        paused=paused,
        watching=watching,
        left=upcoming[0] / US if upcoming else None,
        actions=tuple(c.action for c in upcoming[1]) if upcoming else (),
        flash=flash,
        flash_actions=tuple(c.action for c in recent[1]) if flash else (),
        flash_sound=recent[1][0].sound if flash else None,
        tick=not paused and any(e.lead for now, _, _, events in clocks
                                for e in events(now - us(TICK), now + 1)),
    )
