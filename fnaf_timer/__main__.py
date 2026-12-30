import sys

from . import control

USAGE = """usage: fnaf-timer [command]

  (none)           open the window
  start            start the night, or re-sync it to 0:00
  pause            pause or resume
  reset            stop the cues (also: stop)
  nudge MS         move the timing offset, e.g. nudge -10
  countdown ID     start or restart one of the strategy's countdowns
  mini             switch between the window and the mini widget
  record           save screen captures of the game to captures/, to tune detection
"""


def main():
    match sys.argv[1:]:
        case []:
            if not control.send("show"):
                from .app import run
                sys.exit(run())
        case ["record"]:
            from .record import record
            record()
        case [("start" | "pause" | "reset" | "stop" | "mini")] | [("nudge" | "countdown"), _]:
            if not control.send(*sys.argv[1:]):
                sys.exit("FNAF Timer is not running")
        case _:
            sys.exit(USAGE)


main()
