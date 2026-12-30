# FNAF Timer

Plays rhythm-game style audio cues for Five Nights at Freddy's strategies, so you don't have to watch a clock.

Included: **FNAF 2, Minus 3 (traditional)**. Two soft ticks, then a ping when you should flash Foxy, at every `:X3` and `:X8`.

Needs Linux with Hyprland, PipeWire, `grim` and PySide6.

## Use

```sh
./fnaf-timer
```

1. Pick the game and strategy.
2. Press **Arm**, then start the night. The cues begin when the "12:00 AM" card disappears, and restart when a new night starts.
3. Or press **Start now** to start by hand.

**Stop** silences the cues but keeps watching for the next night. Press it again to stop watching.

If the pings are consistently early or late, change **Offset**. Negative values play them earlier.

## Ticks

Each cue has a row of beats, numbered by seconds before the hit. Click a beat to turn its tick on or off, or use a preset: **No ticks**, **Before ping** (the strategy's default) or **Every second**. Changes apply immediately, even mid-night, and are remembered.

## Hotkeys

`./fnaf-timer start` starts or re-syncs the open app and `./fnaf-timer stop` stops it. In `~/.config/hypr/bindings.lua`:

```lua
o.bind("SUPER + F7", "FNAF Timer: start or re-sync", "/path/to/FNAF-Timer/fnaf-timer start")
o.bind("SUPER + F8", "FNAF Timer: stop", "/path/to/FNAF-Timer/fnaf-timer stop")
```

## If the night isn't detected

Run `./fnaf-timer record` in a terminal, then play through the start of a night. It saves what it sees to `captures/`, with the dark and bright shares in each file name. Adjust `[night_card]` in `games/fnaf2/game.toml` so that only the card matches.

## Add a strategy

Add a `.toml` file to the game's folder and restart the app:

```toml
name = "My strategy"
description = "Shown in the window."

[[cues]]            # repeat this block for more cues
name = "Flash Foxy"
every = 5.0         # seconds between hits
first = 3.0         # first hit, in seconds after the night starts
count_in = [2, 1]   # default ticks, in seconds before each hit (optional)
sound = "ping"      # ping, bell, low or tick
```

To add a game, create `games/<name>/game.toml` with `name` and `night_length`. `[night_card]` is optional; without it, the game only has manual start.

## Tests

```sh
/usr/bin/python3 -m unittest
```

## Credits

The [VT323](https://fonts.google.com/specimen/VT323) font is by Peter Hull, under the SIL Open Font License (`assets/VT323-OFL.txt`). This is a fan project and contains no assets from the games.
