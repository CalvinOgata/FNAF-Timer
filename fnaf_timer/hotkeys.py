"""Keys that work while the game has focus.

Apps can't watch the keyboard under Wayland, so Hyprland gets temporary
bindings that run the fnaf-timer command. No config file is changed, and they
disappear when the app closes or Hyprland reloads.
"""

import json
import os
import shlex
import subprocess

from .presets import ROOT

OWN = "FNAF Timer"  # start of the description of every binding of ours
MODS = {"SHIFT": 1, "CTRL": 4, "ALT": 8, "SUPER": 64}


def hyprland_keys(sequence):
    """("SUPER + F7", modmask, key) for a Qt key sequence such as "Meta+F7"."""
    *mods, key = sequence.replace("Meta", "SUPER").upper().split("+")
    return " + ".join([*mods, key]), sum(MODS[m] for m in mods), key


def _hyprctl(*args):
    return subprocess.run(["hyprctl", *args], capture_output=True, text=True, timeout=2).stdout


class Hotkeys:
    def __init__(self):
        self.available = bool(os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"))
        self._active = False

    def set(self, bindings):
        """Replace our bindings with (sequence, command, label) items.

        Returns messages about keys that other bindings already use.
        """
        if not self.available:
            return []
        try:
            self.clear()
            taken = {}
            for bind in json.loads(_hyprctl("-j", "binds")):
                taken[bind["modmask"], bind["key"].upper()] = bind["description"] or "another action"
            lua, problems = ["fnaf_timer_binds = {}"], []
            for sequence, command, label in bindings:
                keys, mask, key = hyprland_keys(sequence)
                if (mask, key) in taken:
                    # A binding in the user's own config that runs this app is fine.
                    if not taken[mask, key].startswith(OWN):
                        problems.append(f"{sequence} is used by: {taken[mask, key]}")
                    continue
                options = f"description = {json.dumps(f'{OWN}: {label}')}"
                if not mask:
                    # The game still gets the key, and it works while Ctrl is held to flash.
                    options += ", non_consuming = true, transparent = true, ignore_mods = true"
                run = json.dumps(shlex.join([str(ROOT / "fnaf-timer"), *command]))
                lua.append(f"table.insert(fnaf_timer_binds, hl.bind({json.dumps(keys)}, "
                           f"hl.dsp.exec_cmd({run}), {{ {options} }}))")
            self._active = True
            result = _hyprctl("eval", " ".join(lua)).strip()
            if result != "ok":
                problems.append(f"Hyprland refused the hotkeys: {result}")
            return problems
        except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as e:
            return [f"Hotkeys unavailable: {e}"]

    def clear(self):
        if self._active:
            self._active = False
            _hyprctl("eval", "for _, b in ipairs(fnaf_timer_binds or {}) do "
                             "pcall(function() b:remove() end) end fnaf_timer_binds = nil")
