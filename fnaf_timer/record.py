"""Saves captures of the game with their measurements, to tune night_card."""

import time
from pathlib import Path

from . import detector
from .strategies import load_games

FOLDER = Path(__file__).resolve().parent.parent / "captures"


def record():
    cards = [g.night_card for g in load_games()[0] if g.night_card]
    FOLDER.mkdir(exist_ok=True)
    print(f"Saving to {FOLDER} while the game has focus. Ctrl+C to stop.")
    try:
        while True:
            for card in cards:
                window = detector.game_window(card.window_class)
                if window is None:
                    continue
                image = detector.capture(window, card.region)
                dark, bright = detector.measure(detector.parse_ppm(image))
                match = "card" if detector.is_card(card, dark, bright) else "other"
                name = f"{time.strftime('%H%M%S')}-{time.time_ns() // 10**6 % 1000:03}"
                (FOLDER / f"{name}-{match}-dark{dark:.3f}-bright{bright:.4f}.ppm").write_bytes(image)
                print(f"{name}  dark {dark:.3f}  bright {bright:.4f}  {match}")
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
