"""Loads and validates presets.json (strategies and sounds) and night_cards.json."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRESETS_FILE = ROOT / "presets.json"
CARDS_FILE = ROOT / "night_cards.json"

WAVEFORMS = ("sine", "triangle", "square", "sawtooth")
MAX_OFFSET_MS = 500
MAX_LEAD = 10.0
_ID = re.compile(r"[A-Za-z0-9_-]+")
# Browser-style key codes, as used by the "hotkey" setting.
_KEY = re.compile(r"Key([A-Z])|Digit([0-9])|(F(?:[1-9]|1[0-9]|2[0-4]))|(Space)")


class PresetError(Exception):
    pass


@dataclass(frozen=True)
class Tone:
    freq: float
    waveform: str
    duration: float  # seconds
    gain: float
    role: str


@dataclass(frozen=True)
class Cue:
    at: float  # seconds into the period, night or countdown
    action: str
    sound: str
    lead_in: bool
    window: tuple[float, float] | None = None


@dataclass(frozen=True)
class Loop:
    id: str
    label: str
    period: float
    start: float
    end: float
    enabled: bool
    cues: tuple[Cue, ...]


@dataclass(frozen=True)
class Countdown:
    id: str
    label: str
    hotkey: str  # such as "R" or "F5"
    duration: float
    enabled: bool
    cues: tuple[Cue, ...]


@dataclass(frozen=True)
class Preset:
    id: str
    game: str
    name: str
    duration: float
    notes: str
    loops: tuple[Loop, ...]
    one_shots: tuple[Cue, ...]
    countdowns: tuple[Countdown, ...]


@dataclass(frozen=True)
class Config:
    bank: dict[str, Tone]
    leads: tuple[float, ...]  # seconds before a cue, as positive numbers
    lead_sound: str
    offset_ms: int
    presets: tuple[Preset, ...]


@dataclass(frozen=True)
class NightCard:
    window_class: str
    region: tuple[float, float, float, float]
    min_dark: float
    min_bright: float
    max_bright: float
    captures: int


def _fields(data, where, required, optional=()):
    """Checks an object's keys, so a typo is reported instead of ignored."""
    if not isinstance(data, dict):
        raise PresetError(f"{where}: must be an object")
    missing = set(required) - set(data)
    unknown = set(data) - set(required) - set(optional)
    if missing:
        raise PresetError(f"{where}: missing {', '.join(sorted(missing))}")
    if unknown:
        raise PresetError(f"{where}: unknown setting {', '.join(sorted(unknown))}")
    return data


def _number(value, where, low=0.0, high=float("inf")):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PresetError(f"{where}: must be a number")
    if not low <= value <= high or value == float("inf"):
        limit = f"at least {low:g}" if high == float("inf") else f"between {low:g} and {high:g}"
        raise PresetError(f"{where}: must be {limit}")
    return float(value)


def _text(value, where):
    if not isinstance(value, str):
        raise PresetError(f"{where}: must be text")
    return value


def _flag(value, where):
    if not isinstance(value, bool):
        raise PresetError(f"{where}: must be true or false")
    return value


def _id(value, where):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise PresetError(f"{where}: must only use letters, digits, - and _")
    return value


def _items(value, where):
    if not isinstance(value, list):
        raise PresetError(f"{where}: must be a list")
    return [(item, f"{where}[{i}]") for i, item in enumerate(value)]


def _sound(value, where, bank):
    if value not in bank:
        raise PresetError(f"{where}: unknown sound {value!r}")
    return value


def key_name(code, where="hotkey"):
    match = _KEY.fullmatch(code) if isinstance(code, str) else None
    if not match:
        raise PresetError(f"{where}: unsupported key {code!r}; use e.g. KeyR, Digit1, F5 or Space")
    return next(g for g in match.groups() if g)


def _tone(data, where):
    _fields(data, where, ("freqHz", "waveform", "durationMs", "gain"), ("role",))
    if data["waveform"] not in WAVEFORMS:
        raise PresetError(f"{where}.waveform: must be one of {', '.join(WAVEFORMS)}")
    return Tone(
        freq=_number(data["freqHz"], f"{where}.freqHz", 20, 20000),
        waveform=data["waveform"],
        duration=_number(data["durationMs"], f"{where}.durationMs", 5, 2000) / 1000,
        gain=_number(data["gain"], f"{where}.gain", 0, 1),
        role=_text(data.get("role", ""), f"{where}.role"),
    )


def _cue(data, where, bank, limit, time_key="atSec", below=False):
    _fields(data, where, (time_key, "action", "sound"), ("leadInEnabled", "windowSec"))
    at = _number(data[time_key], f"{where}.{time_key}", 0, limit)
    if below and at >= limit:
        raise PresetError(f"{where}.{time_key}: must be less than periodSec")
    window = data.get("windowSec")
    if window is not None:
        window = tuple(_number(n, w) for n, w in _items(window, f"{where}.windowSec"))
        if len(window) != 2 or not window[0] <= at <= window[1]:
            raise PresetError(f"{where}.windowSec: must be [from, to] around {time_key}")
    return Cue(
        at=at,
        action=_text(data["action"], f"{where}.action"),
        sound=_sound(data["sound"], f"{where}.sound", bank),
        lead_in=_flag(data.get("leadInEnabled", False), f"{where}.leadInEnabled"),
        window=window,
    )


def _loop(data, where, bank, night):
    _fields(data, where, ("id", "label", "periodSec", "cues"),
            ("startAtSec", "endAtSec", "enabledByDefault"))
    period = _number(data["periodSec"], f"{where}.periodSec", 0.1)
    start = _number(data.get("startAtSec", 0), f"{where}.startAtSec", 0, night)
    return Loop(
        id=_id(data["id"], f"{where}.id"),
        label=_text(data["label"], f"{where}.label"),
        period=period,
        start=start,
        end=_number(data.get("endAtSec", night), f"{where}.endAtSec", start, night),
        enabled=_flag(data.get("enabledByDefault", True), f"{where}.enabledByDefault"),
        cues=tuple(_cue(c, w, bank, period, below=True)
                   for c, w in _items(data["cues"], f"{where}.cues")),
    )


def _countdown(data, where, bank):
    _fields(data, where, ("id", "label", "hotkey", "durationSec", "cues"), ("enabledByDefault",))
    duration = _number(data["durationSec"], f"{where}.durationSec", 0.1)
    return Countdown(
        id=_id(data["id"], f"{where}.id"),
        label=_text(data["label"], f"{where}.label"),
        hotkey=key_name(data["hotkey"], f"{where}.hotkey"),
        duration=duration,
        enabled=_flag(data.get("enabledByDefault", True), f"{where}.enabledByDefault"),
        cues=tuple(_cue(c, w, bank, duration, "atElapsedSec")
                   for c, w in _items(data["cues"], f"{where}.cues")),
    )


def _preset(data, where, bank):
    _fields(data, where, ("id", "game", "name", "nightDurationSec"),
            ("notes", "loops", "oneShots", "countdowns"))
    where = f"preset {data['id']!r}"
    night = _number(data["nightDurationSec"], f"{where}.nightDurationSec", 1)
    preset = Preset(
        id=_id(data["id"], f"{where}.id"),
        game=_text(data["game"], f"{where}.game"),
        name=_text(data["name"], f"{where}.name"),
        duration=night,
        notes=_text(data.get("notes", ""), f"{where}.notes"),
        loops=tuple(_loop(d, w, bank, night)
                    for d, w in _items(data.get("loops", []), f"{where}.loops")),
        one_shots=tuple(_cue(d, w, bank, night)
                        for d, w in _items(data.get("oneShots", []), f"{where}.oneShots")),
        countdowns=tuple(_countdown(d, w, bank)
                         for d, w in _items(data.get("countdowns", []), f"{where}.countdowns")),
    )
    ids = [x.id for x in preset.loops + preset.countdowns]
    if len(ids) != len(set(ids)):
        raise PresetError(f"{where}: loop and countdown ids must be unique")
    return preset


def _read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise PresetError(f"{path}: {e}") from e


def parse(data):
    """Returns (config, errors). A broken preset is reported and skipped."""
    _fields(data, "presets.json", ("schemaVersion", "audioBank", "presets"), ("defaults",))
    if str(data["schemaVersion"]).split(".")[0] != "1":
        raise PresetError(f"presets.json: unsupported schemaVersion {data['schemaVersion']!r}")
    if not isinstance(data["audioBank"], dict):
        raise PresetError("audioBank: must be an object")
    bank = {_id(name, "audioBank"): _tone(tone, f"audioBank.{name}")
            for name, tone in data["audioBank"].items()}
    defaults = _fields(data.get("defaults", {}), "defaults", (),
                       ("leadInOffsetsSec", "leadInSound", "globalOffsetMs"))
    leads = {-_number(n, w, -MAX_LEAD, -0.01)
             for n, w in _items(defaults.get("leadInOffsetsSec", []), "defaults.leadInOffsetsSec")}
    presets, errors, seen = [], [], set()
    for item, where in _items(data["presets"], "presets"):
        try:
            preset = _preset(item, where, bank)
            if preset.id in seen:
                raise PresetError(f"preset {preset.id!r}: id is used twice")
        except PresetError as e:
            errors.append(str(e))
            continue
        seen.add(preset.id)
        presets.append(preset)
    return Config(
        bank=bank,
        leads=tuple(sorted(leads, reverse=True)),
        lead_sound=_sound(defaults.get("leadInSound", "pre_click"), "defaults.leadInSound", bank),
        offset_ms=int(_number(defaults.get("globalOffsetMs", 0), "defaults.globalOffsetMs",
                              -MAX_OFFSET_MS, MAX_OFFSET_MS)),
        presets=tuple(presets),
    ), errors


def load(path=PRESETS_FILE):
    return parse(_read(path))


def load_cards(path=CARDS_FILE):
    """Night-start detection settings by game. Games not listed start by hand."""
    data = _read(path)
    cards = {}
    for game in _fields(data, "night_cards.json", (), data):
        where = f"night_cards.json: {game}"
        card = _fields(data[game], where, ("windowClass", "region", "minDark", "minBright",
                                           "maxBright", "captures"))
        region = tuple(_number(n, w, 0, 1) for n, w in _items(card["region"], f"{where}.region"))
        if len(region) != 4 or region[0] + region[2] > 1 or region[1] + region[3] > 1:
            raise PresetError(f"{where}.region: must be [x, y, width, height] within 0 to 1")
        cards[game] = NightCard(
            window_class=_text(card["windowClass"], f"{where}.windowClass"),
            region=region,
            min_dark=_number(card["minDark"], f"{where}.minDark", 0, 1),
            min_bright=_number(card["minBright"], f"{where}.minBright", 0, 1),
            max_bright=_number(card["maxBright"], f"{where}.maxBright", 0, 1),
            captures=int(_number(card["captures"], f"{where}.captures", 1)),
        )
    return cards
