"""Measure only the synthetic form on the ephemeral CI emulator."""
import time
from xml.etree import ElementTree

from run import PACKAGE, await_focus, require, wait_for


def category(text):
    if text is None:
        return "absent"
    for tag, value in [
        ("separate", "Option"), ("explicit", "Toggle"), ("basic", "Basic"),
        ("on-state", "Enabled"), ("off-state", "Disabled"), ("lf", "\n"), ("space", " "), ("nbsp", "\u00a0"), ("state", "state"), ("done", "完成"),
        ("zwsp", "\u200b"), ("object", "\ufffc"), ("empty", ""), ("editor-label", "Markdown 原始碼"), ("open", "Open"), ("glyph", "O"),
        ("save", "Save"), ("auto", "Auto"), ("filename", "sample.md"), ("status", "測試中"),
        ("bmp", "樣本421abc"), ("emoji", "樣本421abc🌱"), ("dots", "樣本421abc.."),
        ("questions", "樣本421abc??"), ("replaced", "樣本421abc\ufffd\ufffd")
    ]:
        if text == value:
            return tag
    return "other-" + str(len(text))


def observe(adb):
    result = adb("shell", "am", "start", "-W", "-n", PACKAGE + "/.EditorActivity", "--ez", "inspect", "true")
    require("Status: ok" in result.splitlines(), "inspect start")
    pid = adb("shell", "pidof", PACKAGE)
    for phase in ("empty", "1", "2", "3", "4"):
        await_focus(adb, pid)
        if phase != "empty":
            adb("shell", "input", "keyevent", "KEYCODE_A")
        wait_for(adb, pid, "inspect-" + phase)
        for sample in range(2):
            inspect_fields(adb, phase, sample)
        require(adb("shell", "pidof", PACKAGE) == pid, "inspect process")
    print("PASS form inspection")


def inspect_fields(adb, phase, sample):
    for attempt in range(5):
        time.sleep(0.5)
        raw = adb("shell", "-tt", "uiautomator", "dump", "/dev/tty")
        xml, end, _ = raw.partition("</hierarchy>")
        if not end:
            continue
        nodes = [n for n in ElementTree.fromstring(xml + end).iter("node")
                 if n.get("package") == PACKAGE]
        if any(n.get("class") == "android.widget.EditText" for n in nodes):
            break
    else:
        raise RuntimeError("Editor missing in accessibility tree")
    parents = {child: nodes.index(parent) for parent in nodes for child in parent}
    for index, n in enumerate(nodes):
        kind = n.get("class", "").split(".")[-1]
        fields = [category(n.get(key)) for key in ("text", "content-desc", "hint")]
        if kind in ("Button", "CheckBox", "EditText", "WebView") or fields[:2] != ["empty", "empty"]:
            flags = "".join("1" if n.get(key) == "true" else "0"
                            for key in ("enabled", "clickable", "checkable", "checked"))
            target = str(parents.get(n, "-")) + ">" + str(index)
            flags += "1" if n.get("focused") == "true" else "0"
            print("UI-PROBE", phase, sample, target, kind, *fields, flags, flush=True)
