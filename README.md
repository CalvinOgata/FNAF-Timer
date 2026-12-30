# FNAF Timer

A rhythm engine for Five Nights at Freddy's strategies. It plays a distinct sound for each action at the right moment, so you can react by ear instead of watching a clock.

Included: Minus 3 (Traditional), Minus 3 Toys, Minus Two, Brayden / Blackout-Sync and Minus 7 for FNAF 2, and 50/20 Office-Stall for UCN.

Needs Linux with Hyprland, PipeWire, `grim`, PySide6 and `layer-shell-qt` (for the mini widget).

## Use

```sh
./fnaf-timer
```

Pick a strategy. The **Strategy** tab shows its notes and cues, with switches for its loops and countdowns.

- **Arm** starts the cues by itself when the "12:00 AM" card disappears, and again on each new night (FNAF 2 only).
- **Start** starts by hand. While running it becomes **Re-sync**, which jumps back to 0:00.
- **Pause** freezes the clock and every countdown.
- **Reset** stops the cues but keeps watching for the next night. Press it again to stop watching.

The green digits of the clock are the ones 10-second loops count.

**Offset** moves loop and one-shot cues earlier (negative) or later, by up to 500 ms. Countdowns are timed from your key press, so it doesn't affect them.

**Pre-clicks** are soft clicks before a cue. Choose them in their tab; they are saved for each strategy.

## Mini widget

**Mini** swaps the window for a small timer that stays on top of the game, even in fullscreen. It shows the time and the next action, blinks its border on pre-clicks and lights up on every cue, in a different colour for each sound.

Drag it anywhere on the screen; it remembers its place. While a night runs, clicks pass through it to the game, so move it before you start or while paused. Avoid the middle of the screen, where auto-start looks for the night card; the widget tells you if it is in the way.

To get the window back, click the widget's corner button, double-click it, or press Super+F12.

## Hotkeys

| Key | Action |
|---|---|
| Super+F7 | Start / re-sync |
| Super+F8 | Reset |
| Super+F9 | Pause / resume |
| Super+F10, Super+F11 | Offset 10 ms earlier, later |
| Super+F12 | Mini widget on / off |
| R (Minus 7), M (Minus 3) | Restart the strategy's countdown |

Change them in the **Hotkeys** tab. They work while the game has focus, through temporary Hyprland bindings that disappear when the app closes. Keys already used in your Hyprland config are left alone. Reloading Hyprland's config also removes them; they return the next time a night starts or stops.

The same actions are available as commands: run `./fnaf-timer help` for the list.

## Add a strategy

Add an entry to `presets` in `presets.json` and restart the app. Mistakes are reported in the window, and only the broken preset is skipped.

```json
{
  "id": "my_strategy",
  "game": "FNAF 2",
  "name": "My Strategy",
  "nightDurationSec": 420,
  "notes": "Shown in the Strategy tab.",
  "loops": [],
  "oneShots": [],
  "countdowns": []
}
```

- **`loops`** fire whenever the night clock modulo `periodSec` equals `atSec`, from `startAtSec` to `endAtSec` inclusive. `atSec` follows the night clock and is not shifted by `startAtSec`: in a 10 s loop with `startAtSec` 5, a cue at 4.6 first fires at 0:14.6.
- **`oneShots`** fire once, at `atSec`.
- **`countdowns`** start when you press `hotkey` (such as `KeyR`, `Digit1`, `F5` or `Space`) and fire at `atElapsedSec`.

Each cue has an `action`, a `sound` from `audioBank`, and optionally `leadInEnabled` for pre-clicks and `windowSec` to show the safe window. Cues with the same sound at the same moment play once, and a pre-click that lands exactly on a cue is dropped.

## If the night isn't detected

Run `./fnaf-timer record` in a terminal, then play through the start of a night. It saves what it sees to `captures/`, with the dark and bright shares in each file name. Adjust `night_cards.json` so that only the card matches.

## How it works

| File | Role |
|---|---|
| `presets.json`, `night_cards.json` | Strategies and sounds; night-start detection |
| `fnaf_timer/presets.py` | Validates both files |
| `fnaf_timer/timeline.py` | Works out which sounds fall in a span of time |
| `fnaf_timer/engine.py` | Monotonic night clock, and a scheduler that wakes every 25 ms and looks 100 ms ahead |
| `fnaf_timer/sounds.py`, `audio.py` | Synthesises the sounds and plays them at exact samples |
| `fnaf_timer/hotkeys.py`, `control.py` | Hyprland bindings and the commands they run |
| `fnaf_timer/app.py`, `panels.py`, `monitor.py`, `theme.py` | The window |
| `fnaf_timer/mini.py`, `status.py` | The mini widget and what it shows |
| `fnaf_timer/detector.py`, `record.py` | Watches the screen for the start of a night |

Run the tests with `/usr/bin/python3 -m unittest`.

## Credits

The [VT323](https://fonts.google.com/specimen/VT323) font is by Peter Hull, under the SIL Open Font License (`assets/VT323-OFL.txt`). This is a fan project and contains no assets from the games.
