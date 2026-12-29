"""Exercise a cold recovery preview on this job's disposable emulator."""
from hashlib import sha256
from pathlib import Path
import subprocess
import time
from xml.etree import ElementTree
from preview import PACKAGE, snapshot_preview_visible, observed_page


def adb(*args, timeout=90):
    return subprocess.check_output(["adb", "-s", "emulator-5580", *args], timeout=timeout, text=True).strip()


def launch(recover, expected):
    adb("logcat", "-c")
    result = adb("shell", "am", "start", "-W", "-n", PACKAGE + "/.EditorActivity",
                 "--ez", "recover", str(recover).lower())
    assert "Status: ok" in result.splitlines()
    for _ in range(60):
        lines = adb("logcat", "-d", "-v", "raw", "EditorFixture:I", "*:S").splitlines()
        lines = [line for line in lines if line != "--------- beginning of main"]
        if lines:
            assert lines == [expected], lines
            pid = adb("shell", "pidof", PACKAGE)
            assert pid.isdigit()
            print(expected, pid)
            return pid
        time.sleep(1)
    raise RuntimeError("Missing recovery event")


print("preview", sha256(Path(__file__).with_name("preview.py").read_bytes()).hexdigest())
assert "Success" in adb("install", "-t", "editor/fixture.apk")
first = launch(False, "saved-prior")
adb("shell", "am", "force-stop", PACKAGE)
second = launch(True, "preview-ready")
assert second != first
# The WebView reports the DOM before the window transition finishes.
time.sleep(4)
assert adb("shell", "pidof", PACKAGE) == second
focus = [line for line in adb("shell", "dumpsys", "window").splitlines() if "mCurrentFocus=" in line]
assert len(focus) == 1 and PACKAGE + "/" in focus[0], "Fixture is not in the foreground"
xml = observed_page(adb, second)
assert adb("shell", "pidof", PACKAGE) == second
# Log only our synthetic test hierarchy. No system UI or device identifiers.
for node in ElementTree.fromstring(xml.partition("</hierarchy>")[0] + "</hierarchy>").iter("node"):
    if node.get("package") == PACKAGE:
        print(*(node.get(k, "") for k in ("class", "text", "content-desc", "enabled", "clickable", "bounds")))
assert snapshot_preview_visible(xml, "gn12cd34.md", "原文12cd34🌱")
assert not snapshot_preview_visible(xml, "gn12cd34.md", "新版12cd34🌱")
assert not snapshot_preview_visible(xml, "other.md", "原文12cd34🌱")
assert not snapshot_preview_visible(xml.replace("快照 · ", "草稿 · "), "gn12cd34.md", "原文12cd34🌱")
print("PASS prior snapshot only")
