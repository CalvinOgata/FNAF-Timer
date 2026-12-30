"""Loads games and strategies from TOML files.

games/<game>/game.toml describes the game; every other .toml file beside it is
a strategy.
"""

import tomllib
from dataclasses import dataclass
from pathlib import Path

from .sounds import SOUNDS

GAMES_DIR = Path(__file__).resolve().parent.parent / "games"


class StrategyError(Exception):
    pass


@dataclass(frozen=True)
class Cue:
    name: str
    every: float
    first: float
    count_in: tuple[float, ...] = ()
    sound: str = "ping"


@dataclass(frozen=True)
class Strategy:
    id: str
    name: str
    description: str
    cues: tuple[Cue, ...]


@dataclass(frozen=True)
class NightCard:
    window_class: str
    region: tuple[float, float, float, float]
    min_dark: float
    min_bright: float
    max_bright: float
    captures: int


@dataclass(frozen=True)
class Game:
    id: str
    name: str
    night_length: float
    night_card: NightCard | None  # None: this game only supports manual start
    strategies: tuple[Strategy, ...]


def _read(path):
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise StrategyError(f"{path}: {e}") from e


def _number(value, what, minimum=0.0):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{what} must be a number")
    if not minimum <= value < float("inf"):
        raise ValueError(f"{what} must be at least {minimum:g}")
    return float(value)


def _parse_cue(data):
    unknown = set(data) - {"name", "every", "first", "count_in", "sound"}
    if unknown:
        raise ValueError(f"unknown cue setting: {', '.join(sorted(unknown))}")
    sound = data.get("sound", "ping")
    if sound not in SOUNDS:
        raise ValueError(f"unknown sound {sound!r}; choose from {', '.join(SOUNDS)}")
    return Cue(
        name=str(data["name"]),
        every=_number(data["every"], "every", 0.1),
        first=_number(data["first"], "first"),
        count_in=tuple(_number(n, "count_in") for n in data.get("count_in", [])),
        sound=sound,
    )


def _parse_card(data):
    region = tuple(_number(n, "region") for n in data["region"])
    if len(region) != 4 or region[0] + region[2] > 1 or region[1] + region[3] > 1:
        raise ValueError("region must be [x, y, width, height] within 0 to 1")
    return NightCard(
        window_class=str(data["window_class"]),
        region=region,
        min_dark=_number(data["min_dark"], "min_dark"),
        min_bright=_number(data["min_bright"], "min_bright"),
        max_bright=_number(data["max_bright"], "max_bright"),
        captures=int(_number(data["captures"], "captures", 1)),
    )


def _parse(path, build):
    data = _read(path)
    try:
        return build(data)
    except KeyError as e:
        raise StrategyError(f"{path}: missing setting {e}") from e
    except (TypeError, ValueError, AttributeError) as e:
        raise StrategyError(f"{path}: {e}") from e


def load_strategy(path):
    def build(data):
        cues = tuple(_parse_cue(c) for c in data["cues"])
        if not cues:
            raise ValueError("needs at least one [[cues]] entry")
        return Strategy(path.stem, str(data["name"]), str(data.get("description", "")), cues)

    return _parse(path, build)


def load_games(root=GAMES_DIR):
    """Returns (games, errors). A broken file is reported and skipped."""
    games, errors = [], []
    for game_file in sorted(Path(root).glob("*/game.toml")):
        strategies = []
        for path in sorted(game_file.parent.glob("*.toml")):
            if path == game_file:
                continue
            try:
                strategies.append(load_strategy(path))
            except StrategyError as e:
                errors.append(str(e))

        def build(data):
            card = data.get("night_card")
            return Game(
                id=game_file.parent.name,
                name=str(data["name"]),
                night_length=_number(data["night_length"], "night_length", 1),
                night_card=_parse_card(card) if card is not None else None,
                strategies=tuple(strategies),
            )

        try:
            games.append(_parse(game_file, build))
        except StrategyError as e:
            errors.append(str(e))
    return games, errors
