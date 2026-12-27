"""Only for a fresh CI AVD. Never interact with app dialogs or unknown windows."""
import re
from xml.etree import ElementTree

SYSTEM_BUSY = re.compile(
    r"Window\{[0-9a-fA-F]+ u0 Application Not Responding: com\.android\.(launcher3|systemui)\}"
)


def wait_button(dump):
    start = dump.find("<hierarchy")
    end = dump.find("</hierarchy>")
    if start < 0 or end < start:
        return None
    root = ElementTree.fromstring(dump[start:end + len("</hierarchy>")])
    buttons = [node for node in root.iter("node")
               if node.get("package") == "android" and node.get("resource-id") == "android:id/aerr_wait"
               and node.get("text") == "Wait" and node.get("enabled") == "true"
               and node.get("clickable") == "true"]
    if len(buttons) != 1:
        return None
    bounds = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", buttons[0].get("bounds", ""))
    if not bounds:
        return None
    left, top, right, bottom = map(int, bounds.groups())
    if left < right and top < bottom:
        return str((left + right) // 2), str((top + bottom) // 2)
    return None


def wait_for_system(adb, focus):
    if len(focus) != 1 or not SYSTEM_BUSY.fullmatch(focus[0]):
        return False
    point = wait_button(adb("shell", "uiautomator", "dump", "/dev/tty"))
    if not point:
        # A transient system dialog can vanish during the hierarchy dump.
        # Leave the screen untouched. The bounded focus loop checks again.
        return False
    state = adb("shell", "dumpsys", "window", "displays")
    if re.findall(r"^\s*mCurrentFocus=(.+)$", state, re.MULTILINE) != focus:
        return False
    print("Waiting for the AVD system component", flush=True)
    adb("shell", "input", "tap", *point)
    return True
