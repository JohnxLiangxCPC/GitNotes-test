"""Measure the disposable multiline editor only on a clean AOSP emulator."""
import re
import time
from xml.etree import ElementTree

from run import PACKAGE, await_focus, receipt, require, wait_for

SOURCE = "\ufeff# gn12cd34  \r\n\r\nalpha\r\n\r\n{{未知}} e\u0301  "
EDIT = SOURCE.replace("alpha", "bravo")


def category(text):
    if text is None:
        return "absent"
    if text in ("", " ", "\n", "\u00a0", "sample.md", "Open", "Restore", "state", "gn12cd34",
                "alpha", "bravo", "Initial", "saved", "Restored", "Markdown 原始碼"):
        return ascii(text)
    for value, name in ((SOURCE, "source"), (EDIT, "edit")):
        visible = value[1:].replace("\r\n", "\n")
        if text == visible:
            return name
        if text.replace("\u00a0", " ") == visible:
            return name + "-nbsp"
        if text in visible and len(text) > 1:
            return f"{name}[{visible.index(text)}:{visible.index(text)+len(text)}]"
        # Limit diagnostics to known fixture characters.
        if set(text) <= set(visible + "\u00a0\u200b\r\ufffc") and len(text) <= 80:
            return ascii(text)
    return "other-" + str(len(text))


def inspect_fields(adb, phase, pid):
    await_focus(adb, pid)
    for sample in range(2):
        for attempt in range(4):
            time.sleep(0.5)
            raw = adb("shell", "-tt", "uiautomator", "dump", "/dev/tty")
            xml, end, _ = raw.partition("</hierarchy>")
            if not end:
                continue
            nodes = [n for n in ElementTree.fromstring(xml + end).iter("node") if n.get("package") == PACKAGE]
            if any(n.get("text") == "sample.md" for n in nodes):
                break
        else:
            raise RuntimeError("Missing form in accessibility tree")
        parents = {child: nodes.index(parent) for parent in nodes for child in parent}
        for index, n in enumerate(nodes):
            kind = n.get("class", "").split(".")[-1]
            fields = [category(n.get(key)) for key in ("text", "content-desc", "hint")]
            flags = "".join("1" if n.get(key) == "true" else "0" for key in ("enabled", "clickable", "focused"))
            bounds = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", n.get("bounds", ""))
            if bounds:
                left, top, right, bottom = map(int, bounds.groups())
                flags += "-" + ("w" if right > left else "0") + ("h" if bottom > top else "0")
            print("MULTI", phase, sample, str(parents.get(n, "-")) + ">" + str(index), kind, *fields, flags)
        require(adb("shell", "pidof", PACKAGE) == pid, "stable process")


def observe(adb):
    original = receipt(SOURCE.encode())
    updated = receipt(EDIT.encode())
    seen = set()
    for phase, expected, steps in [("initial", "loaded", [("A", "preview", "preview"), ("C", original, "unchanged")]),
                                   ("reload", "loaded", [("B", "saved", "edited"), ("D", updated, "blurred")]),
                                   ("restore", "restored", [("X", updated, "control")])]:
        result = adb("shell", "am", "start", "-W", "-n", PACKAGE + "/.EditorActivity", "--ez", "inspect", "true")
        require("Status: ok" in result.splitlines(), "start")
        pid = adb("shell", "pidof", PACKAGE)
        require(pid.isdecimal() and pid not in seen, "new process")
        seen.add(pid)
        print("READ", phase, pid, wait_for(adb, pid, expected), flush=True)
        inspect_fields(adb, phase, pid)
        for key, stage, label in steps:
            adb("shell", "input", "keyevent", "KEYCODE_" + key)
            print("READ", label, pid, wait_for(adb, pid, stage), flush=True)
            inspect_fields(adb, label, pid)
        adb("shell", "am", "force-stop", PACKAGE)
    print("PASS exact source, changed and recovered UTF-8 with two restarts")
