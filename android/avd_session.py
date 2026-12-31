"""Check primary-user storage and the Android system service between test steps."""

import re


def check_session(shell, previous=None):
    # The boot property can remain set after system_server exits.
    server = shell("pidof", "system_server")
    if not re.fullmatch(r"[1-9][0-9]*", server) or (previous is not None and server != previous):
        raise RuntimeError("Missing or changed Android system server")
    if (shell("getprop", "sys.boot_completed") != "1"
            or shell("am", "get-current-user") != "0"
            or shell("am", "get-started-user-state", "0") != "RUNNING_UNLOCKED"):
        raise RuntimeError("Expected a booted emulator with the primary user unlocked")
    if shell("pidof", "system_server") != server:
        raise RuntimeError("Android system server changed during the readiness check")
    return server
