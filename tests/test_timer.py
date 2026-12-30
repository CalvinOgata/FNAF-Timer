import copy
import json
import random
import unittest

from fnaf_timer import detector, presets, timeline
from fnaf_timer.engine import Engine
from fnaf_timer.status import snapshot
from fnaf_timer.timeline import Setup, us

RAW = json.loads(presets.PRESETS_FILE.read_text())
CONFIG, ERRORS = presets.load()
PRESETS = {p.id: p for p in CONFIG.presets}


def setup(id, leads=(1.0, 0.5), enabled=None):
    p = PRESETS[id]
    if enabled is None:
        enabled = {x.id for x in p.loops + p.countdowns if x.enabled}
    return Setup(p, frozenset(enabled), tuple(leads), "pre_click")


def everything(id):
    p = PRESETS[id]
    return setup(id, enabled={x.id for x in p.loops + p.countdowns})


def whole_night(s):
    return timeline.night_events(s, 0, us(s.preset.duration) + 1)


def times(events, sound):
    return [e.at / timeline.US for e in events if e.sound == sound]


class FakePlayer:
    """Records what would be heard. Sounds not yet due can be cancelled."""

    latency = 0.06

    def __init__(self, clock):
        self.clock = clock
        self.all = []

    def play_at(self, when, sound, tag=None, key=None):
        self.all.append((when, sound, tag, key))

    def cancel(self, tag):
        begun = self.clock() + self.latency
        gone = [p for p in self.all if p[2] == tag and p[0] > begun]
        self.all = [p for p in self.all if p not in gone]
        return [p[3] for p in gone]


class Loops(unittest.TestCase):
    def test_start_gate_uses_night_clock(self):
        events = whole_night(setup("fnaf2_minus3_toys"))
        self.assertEqual(times(events, "mask_off")[:3], [14.6, 24.6, 34.6])  # not 4.6
        self.assertEqual(times(events, "cams_up")[:3], [5.1, 15.1, 25.1])
        self.assertEqual(times(events, "cams_down_mask")[0], 9.3)

    def test_minus3_and_brayden_beats(self):
        self.assertEqual(times(whole_night(setup("fnaf2_minus3_traditional")), "flash_anchor"),
                         list(range(3, 420, 5)))
        self.assertEqual(times(whole_night(setup("fnaf2_brayden")), "cams_up")[:2], [21.5, 31.5])

    def test_end_gate(self):
        events = whole_night(setup("ucn_50_20"))
        self.assertEqual(times(events, "cams_up"), [31, 61, 91, 121, 151, 181, 211, 241])
        self.assertEqual(times(events, "cams_down_mask")[-1], 253)

    def test_gates_are_inclusive(self):
        raw = copy.deepcopy(RAW)
        raw["presets"][0]["loops"][0].update(startAtSec=8.0, endAtSec=18.0)
        config, errors = presets.parse(raw)
        self.assertEqual(errors, [])
        s = Setup(config.presets[0], frozenset({"foxy_mask_anchor"}), (), "pre_click")
        self.assertEqual(times(whole_night(s), "flash_anchor"), [8, 13, 18])

    def test_matches_modulo_definition(self):
        """Compare every preset against the rule applied to each 0.1 s step."""
        for id in PRESETS:
            s = everything(id)
            expected = {(us(c.at), c.sound) for c in s.preset.one_shots}
            for loop in s.preset.loops:
                for cue in loop.cues:
                    for t in range(0, us(s.preset.duration) + 1, 100_000):
                        if (t % us(loop.period) == us(cue.at)
                                and us(loop.start) <= t <= us(loop.end)):
                            expected.add((t, cue.sound))
            found = [(e.at, e.sound) for e in whole_night(s) if not e.lead]
            self.assertEqual(sorted(expected), sorted(found), id)

    def test_disabled_loop_is_silent(self):
        self.assertEqual(whole_night(setup("fnaf2_minus7")), [])


class LeadIns(unittest.TestCase):
    def test_exact_offsets(self):
        events = whole_night(setup("fnaf2_minus3_traditional", leads=(1.0, 0.5, 0.25)))
        self.assertEqual(times(events, "pre_click")[:6], [2, 2.5, 2.75, 7, 7.5, 7.75])

    def test_skipped_where_disabled(self):
        clicks = times(whole_night(setup("fnaf2_minus3_toys")), "pre_click")
        self.assertEqual(clicks[:6], [3.5, 4, 8.3, 8.8, 13.6, 14.1])  # none for 5.1

    def test_none_before_the_night(self):
        events = whole_night(setup("fnaf2_minus3_traditional", leads=(4.0, 3.0)))
        self.assertEqual(times(events, "pre_click")[:3], [0, 4, 5])

    def test_no_sound_twice_at_once(self):
        for id in PRESETS:
            events = whole_night(everything(id))
            self.assertEqual(len(events), len({(e.at, e.sound) for e in events}), id)
            cues = {e.at for e in events if not e.lead}
            self.assertFalse([e for e in events if e.lead and e.at in cues], id)


class Scheduling(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.player = FakePlayer(lambda: self.now)
        self.engine = Engine(self.player, lambda: self.now)
        self.random = random.Random(1)

    def run_for(self, seconds):
        end = self.now + seconds
        while self.now < end:
            self.now = min(end, self.now + self.random.uniform(0.001, 0.06))
            self.engine.tick()

    def heard(self, start=1000.0):
        return sorted((round(when - start, 5), sound) for when, sound, _, _ in self.player.all)

    def expected(self, s, offset=0.0):
        return sorted((round(e.at / timeline.US + offset, 5), e.sound) for e in whole_night(s))

    def test_whole_night_once_each_without_drift(self):
        for id in PRESETS:
            for offset in (0, -500, 500):
                with self.subTest(id=id, offset=offset):
                    self.setUp()
                    s = everything(id)
                    self.engine.load(s)
                    self.engine.set_offset(offset)
                    self.engine.start()
                    self.run_for(s.preset.duration + 2)
                    self.assertEqual(self.heard(), self.expected(s, offset / 1000))
                    self.assertFalse(self.engine.running)

    def test_scheduled_ahead_of_time(self):
        self.engine.load(everything("fnaf2_minus3_toys"))
        self.engine.start()
        margins = []
        play = self.player.play_at
        self.player.play_at = lambda when, *a: (margins.append(when - self.now), play(when, *a))
        self.run_for(60)
        self.assertGreater(min(margins), self.player.latency)
        self.assertLessEqual(max(margins), self.player.latency + 0.1 + 1e-6)

    def test_changing_offset_never_repeats(self):
        self.engine.load(setup("fnaf2_minus3_traditional"))
        self.engine.start()
        for _ in range(200):
            self.engine.set_offset(self.random.choice((-500, -100, 0, 100, 500)))
            self.run_for(0.5)
        keys = [(p[1], p[3]) for p in self.player.all]
        self.assertEqual(len(keys), len(set(keys)))

    def test_pause_keeps_every_cue(self):
        s = setup("fnaf2_minus3_toys")
        self.engine.load(s)
        self.engine.start()
        for _ in range(40):
            self.run_for(self.random.uniform(0.1, 2))
            self.engine.toggle_pause()
            self.run_for(1)
            self.engine.toggle_pause()
        reached = self.engine.elapsed()
        self.run_for(0.2)
        keys = sorted(p[3] for p in self.player.all)
        wanted = [e.at for e in timeline.night_events(s, 0, us(reached))]
        self.assertEqual(keys[:len(wanted)], wanted)
        self.assertEqual(len(keys), len(set(keys)))

    def test_countdown_and_reset(self):
        self.engine.load(setup("fnaf2_minus7"))
        self.engine.set_offset(300)  # must not move countdowns
        self.engine.trigger("cam_stun_666")
        self.run_for(4.95)  # the 5.0 warning is already queued
        self.engine.trigger("cam_stun_666")
        self.run_for(8)
        late = [h for h in self.heard() if h[0] > 5.1]
        self.assertEqual(late, [(9.95, "soft_reminder"), (10.75, "urgent_warning")])
        self.assertIsNone(self.engine.countdown_left(PRESETS["fnaf2_minus7"].countdowns[0]))

    def test_disabled_countdown_is_ignored(self):
        self.engine.load(setup("fnaf2_minus3_traditional"))
        self.engine.trigger("manual_vent_mask")
        self.run_for(6)
        self.assertEqual(self.player.all, [])

    def test_reset_silences(self):
        self.engine.load(setup("fnaf2_minus3_traditional"))
        self.engine.start()
        self.run_for(2.0)
        self.engine.reset()
        before = len(self.player.all)
        self.run_for(5)
        self.assertEqual(len(self.player.all), before)


class MiniStatus(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.engine = Engine(FakePlayer(lambda: self.now), lambda: self.now)

    def at(self, seconds, s, offset=0):
        self.now = 1000.0 + seconds
        return snapshot(self.engine, s, offset)

    def test_lights_up_with_each_sound(self):
        s = setup("fnaf2_minus3_toys")
        self.engine.load(s)
        self.assertIsNone(self.at(0, s).left)
        self.engine.start(1000.0)
        for event in timeline.night_events(s, 0, us(60)):
            at = event.at / timeline.US
            before, after = self.at(at - 0.01, s), self.at(at + 0.01, s)
            if event.lead:
                self.assertTrue(after.tick and not before.tick)
            else:
                self.assertAlmostEqual(before.left, 0.01, 4)
                self.assertEqual(after.flash_sound, event.sound)
                self.assertEqual(after.flash_actions, before.actions)
                self.assertGreater(after.flash, 0.9)
        self.assertEqual(self.at(9.35, s, offset=200).flash, 0)  # sounds at 9.5
        self.assertGreater(self.at(9.55, s, offset=200).flash, 0)

    def test_countdowns_are_included(self):
        s = setup("fnaf2_minus7")
        self.engine.load(s)
        self.engine.start(1000.0)
        self.engine.trigger("cam_stun_666", 1002.0)
        self.assertAlmostEqual(self.at(6, s).left, 1, 4)
        self.assertEqual(self.at(7.85, s).flash_sound, "urgent_warning")

    def test_pause_goes_dark(self):
        s = setup("fnaf2_minus3_traditional")
        self.engine.load(s)
        self.engine.start(1000.0)
        self.assertGreater(self.at(3.1, s).flash, 0)
        self.engine.toggle_pause()
        self.assertEqual((self.at(3.1, s).flash, self.at(9, s).paused), (0, True))


class NextCue(unittest.TestCase):
    def test_simultaneous_cues(self):
        s = setup("ucn_50_20")
        at, cues = timeline.next_cues(s, us(30.9))
        self.assertEqual((at, len(cues)), (us(31), 2))
        self.assertEqual(timeline.last_cues(s, us(30.9))[0], us(13))

    def test_ends(self):
        s = setup("fnaf2_minus3_traditional")
        self.assertIsNone(timeline.next_cues(s, us(418)))
        self.assertIsNone(timeline.last_cues(s, us(1)))


class Validation(unittest.TestCase):
    def test_shipped_file_is_valid(self):
        self.assertEqual(ERRORS, [])
        self.assertEqual(len(PRESETS), 6)
        self.assertIn("FNAF 2", presets.load_cards())

    def test_broken_preset_is_skipped_and_named(self):
        changes = {
            "atSec": lambda p: p["loops"][0]["cues"][0].update(atSec=5.0),
            "sound": lambda p: p["loops"][0]["cues"][0].update(sound="nope"),
            "periodSec": lambda p: p["loops"][0].update(periodSec=0),
            "startAtSecs": lambda p: p["loops"][0].update(startAtSecs=1),
            "hotkey": lambda p: p["countdowns"][0].update(hotkey="KeyRR"),
            "unique": lambda p: p["countdowns"][0].update(id="foxy_mask_anchor"),
            "leadInEnabled": lambda p: p["loops"][0]["cues"][0].update(leadInEnabled="yes"),
            "loops": lambda p: p.update(loops={}),
        }
        for word, change in changes.items():
            raw = copy.deepcopy(RAW)
            change(raw["presets"][0])
            config, errors = presets.parse(raw)
            self.assertEqual((len(config.presets), len(errors)), (5, 1), word)
            self.assertIn(word, errors[0])
            self.assertIn("fnaf2_minus3_traditional", errors[0])

    def test_unknown_schema_is_refused(self):
        with self.assertRaises(presets.PresetError):
            presets.parse({**RAW, "schemaVersion": "2.0"})


class Detection(unittest.TestCase):
    """Synthetic images; real captures are still needed to tune the thresholds."""

    def matches(self, *parts):
        pixels = b"".join(bytes([value]) * count for value, count in parts)
        ppm = b"P6\n100 100\n255\n" + pixels
        card = presets.load_cards()["FNAF 2"]
        return detector.is_card(card, *detector.measure(detector.parse_ppm(ppm)))

    def test_only_card_matches(self):
        self.assertTrue(self.matches((0, 29000), (255, 1000)))
        self.assertFalse(self.matches((0, 30000)))  # blackout
        self.assertFalse(self.matches((0, 15000), (90, 14000), (255, 1000)))  # office

    def test_start_is_when_card_disappears(self):
        night = detector.NightStart(3)
        self.assertEqual([night.update(m, t) for t, m in enumerate([1, 1, 1, 0, 0])],
                         [None, None, None, 2.5, None])

    def test_brief_match_is_ignored(self):
        night = detector.NightStart(3)
        self.assertEqual([night.update(m, t) for t, m in enumerate([1, 1, 0, 1, 0])], [None] * 5)

    def test_restarts_after_death(self):
        night = detector.NightStart(2)
        results = [night.update(m, t) for t, m in enumerate([1, 1, 0, 0, 1, 1, 0])]
        self.assertEqual([r for r in results if r], [1.5, 5.5])


if __name__ == "__main__":
    unittest.main()
