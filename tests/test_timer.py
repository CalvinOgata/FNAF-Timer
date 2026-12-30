import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from fnaf_timer import detector, schedule, strategies


def game(root=strategies.GAMES_DIR):
    games, errors = strategies.load_games(root)
    assert not errors, errors
    return games[0]


class Schedule(unittest.TestCase):
    def setUp(self):
        self.cues = game().strategies[0].cues

    def test_minus3_hits_whole_night(self):
        self.assertEqual(schedule.hits(self.cues[0], 420), list(range(3, 420, 5)))

    def test_count_in(self):
        self.assertEqual(schedule.sounds(self.cues, 9), [
            (1, "tick"), (2, "tick"), (3, "ping"), (6, "tick"), (7, "tick"), (8, "ping")])

    def test_every_second(self):
        self.assertEqual(schedule.every_second(self.cues[0]), (4, 3, 2, 1))
        cue = replace(self.cues[0], count_in=schedule.every_second(self.cues[0]))
        times = [t for t, _ in schedule.sounds([cue], 60)]
        self.assertEqual(times, list(range(0, 59)))  # one sound a second, up to the last hit

    def test_next_hit(self):
        self.assertEqual(schedule.next_hit(self.cues, 3, 420)[0], 8)
        self.assertIsNone(schedule.next_hit(self.cues, 418, 420))


class Loading(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "g").mkdir()
        self.write("game", 'name = "G"\nnight_length = 60')

    def write(self, name, text):
        (self.root / "g" / f"{name}.toml").write_text(text)

    def test_new_strategy_needs_no_code(self):
        for name in "ab":
            self.write(name, f'name = "{name}"\n[[cues]]\nname = "x"\nevery = 2\nfirst = 1')
        g = game(self.root)
        self.assertEqual([s.name for s in g.strategies], ["a", "b"])
        self.assertIsNone(g.night_card)

    def test_broken_files_are_reported(self):
        broken = {
            "syntax": "name = ",
            "missing": 'name = "x"',
            "zero": 'name = "x"\n[[cues]]\nname = "x"\nevery = 0\nfirst = 1',
            "sound": 'name = "x"\n[[cues]]\nname = "x"\nevery = 1\nfirst = 1\nsound = "no"',
            "shape": 'name = "x"\ncues = 3',
        }
        for name, text in broken.items():
            self.write(name, text)
        games, errors = strategies.load_games(self.root)
        self.assertEqual(games[0].strategies, ())
        self.assertEqual(len(errors), len(broken))
        for name in broken:
            self.assertTrue(any(f"{name}.toml" in e for e in errors))


class Detection(unittest.TestCase):
    """Synthetic images; real captures are still needed to tune the thresholds."""

    def matches(self, *parts):
        pixels = b"".join(bytes([value]) * count for value, count in parts)
        ppm = b"P6\n100 100\n255\n" + pixels
        return detector.is_card(game().night_card, *detector.measure(detector.parse_ppm(ppm)))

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
