import sys

from . import control

USAGE = """usage: fnaf-timer [command]

  (none)   open the window
  start    start or re-sync the cues now
  stop     stop the cues
  record   save screen captures of the game to captures/, to tune detection
"""


def main():
    args = sys.argv[1:]
    if args in (["start"], ["stop"]):
        if not control.send(args[0]):
            sys.exit("FNAF Timer is not running")
    elif args == ["record"]:
        from .record import record
        record()
    elif args:
        sys.exit(USAGE)
    elif not control.send("show"):
        from .app import run
        sys.exit(run())


main()
