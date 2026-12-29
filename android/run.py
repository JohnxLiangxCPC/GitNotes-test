"""Check only the disposable probe on the dedicated CI emulator."""
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import time

api, apk = int(sys.argv[1]), Path(sys.argv[2])
package = 'dev.note.storageprobe'
assert api in (35, 36)
if not __debug__:
    raise RuntimeError("assertions required")


def adb(*args, check=True):
    return subprocess.run(['adb', '-s', 'emulator-5580', *args],
                          check=check, stdout=subprocess.PIPE, timeout=60).stdout


def shell(*args):
    return adb('shell', *args).decode().strip()


assert shell('getprop', 'ro.build.version.sdk') == str(api)
assert shell('getprop', 'ro.product.cpu.abi') == 'x86_64'
pagesize = int(shell('getconf', 'PAGE_SIZE'))
print(f'Android getconf PAGE_SIZE={pagesize}', flush=True)
assert api == 35 or pagesize == 16384
assert b'Success' in adb('install', '-t', '--no-incremental', str(apk))
installed = shell('pm', 'path', package)
assert re.fullmatch(r'package:/data/app/[A-Za-z0-9~_./+=-]+/base\.apk', installed), installed
assert adb('shell', '-T', 'cat', installed.removeprefix('package:')) == apk.read_bytes()
print("Installed test APK", sha256(apk.read_bytes()).hexdigest(), flush=True)


def wait(name):
    until = time.monotonic() + 70
    while time.monotonic() < until:
        if "files" not in shell("run-as", package, "ls").split():
            time.sleep(.4)
            continue
        files = shell("run-as", package, "ls", "files").split()
        if "failure" in files:
            raise RuntimeError(shell("run-as", package, "cat", "files/failure"))
        if name in files:
            return shell("run-as", package, "cat", "files/" + name)
        time.sleep(.4)
    raise TimeoutError(name)


def launch(reopen):
    res = shell("am","start","-W","--user","0","-n",package+"/.Probe",
                "--ez","reopen","true" if reopen else "false")
    assert "Status: ok" in res, res


launch(False)
metrics = []
for i in range(6):
    row = json.loads(wait(f"step{i}"))
    print("Measured", row, flush=True)
    metrics.append(row)
    if i == 2:
        # A single hardware key in the disposable emulator with its IME visible.
        focus = shell("dumpsys", "window", "displays")
        assert any("mCurrentFocus=" in line and package+"/" in line for line in focus.splitlines())
        shell("input", "keyevent", "KEYCODE_X")

shell("am", "force-stop", package)
launch(True)
new = int(wait("recovered"))
print("Recovered draft in new PID", new, flush=True)
assert len({m["pid"] for m in metrics}) == 1 and new != metrics[0]["pid"]
assert metrics[0]["web"] == metrics[5]["web"], "wrong final height"
for i, m in enumerate(metrics):
    assert m["step"] == i and m["correct"], i
    assert m["ime"] == (1 <= i <= 3) == (m["systemKeyboard"] > 0), i
    assert (m["w"] > m["h"]) == (2 <= i <= 4), i
    assert m["available"] == m["web"], ("insets", i)
    assert abs(m["height"]*m["dpr"] - m["web"]) <= 3, ("viewport", i)
    assert m["visible"], ("clipped", i)
    assert not m["ime"] or m["focus"], ("focus", i)
print("PASS all six keyboard layouts and recovered draft")
