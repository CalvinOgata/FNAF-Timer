"""Commands sent to the running app, kept light so hotkeys react quickly."""

import os
import socket
import time


def socket_path():
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "fnaf-timer.sock")


def send(*command):
    """Returns False if the app is not running."""
    # The key press time goes along, so launch delay doesn't shift the cues.
    message = f"{time.monotonic()} {' '.join(command)}\n".encode()
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(1)
        try:
            s.connect(socket_path())
            s.sendall(message)
        except OSError:
            return False
    return True
