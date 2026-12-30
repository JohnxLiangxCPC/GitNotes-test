"""Only a fresh disposable CI emulator. No user device or Git Notes package."""
from pathlib import Path
from hashlib import sha256
import re
import secrets
import subprocess
import sys
from time import sleep

if not __debug__:
    raise RuntimeError("checks required")
directory = Path(sys.argv[1])
primary = "dev.example.probe"
secondary = primary + ".parallel"
activity = "/" + primary + ".Check"


def adb(*args, check=True):
    return subprocess.run(["adb", "-s", "emulator-5580", *args], check=check,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)


def shell(*args):
    return adb("shell", *args).stdout.decode().strip()


assert shell("getprop", "ro.kernel.qemu") == "1"
assert shell("getprop", "ro.build.version.sdk") == sys.argv[2]
packages = shell("pm", "list", "packages", "-u").splitlines()
assert "package:android" in packages and all("package:" + p not in packages for p in (primary, secondary))
print("Page size", shell("getconf", "PAGE_SIZE"), flush=True)

def receipt(pid, expected):
    for _ in range(90):
        logs = shell("logcat", "-d", "-v", "raw", "-s", "StorageProbe:I")
        found = re.search(r"^" + pid + r" ([0-9.]+) (.*)$", logs, re.M)
        if found:
            assert found[2] == expected, found[2]
            print('WebView', found[1], 'PID', pid, expected, flush=True)
            return
        sleep(.4)
    raise RuntimeError("Missing WebView receipt")

seeds = {p: secrets.token_hex(16) for p in (primary, secondary)}
assert seeds[primary] != seeds[secondary]
installed, owners_by_package = {}, {}
pids = set()


def observe(package, name, rejection=None):
    nonce = seeds[package]
    raw = ("\ufeff# 日記 🌱  \r\n\r\n" + nonce + "\r\ne\u0301\t  ").encode()
    draft = ("\ufeff# 草稿 🌙  \r\n" + nonce + "\r\ne\u0301\t  ").encode()
    expected = f"restored {len(draft)} {sha256(draft).hexdigest()}"
    fresh = package not in installed
    if name:
        apk = directory / (name + ".apk")
        result = adb("install", "--no-incremental", "-R" if fresh else "-r", str(apk), check=False)
        if rejection:
            assert result.returncode and rejection.encode() in result.stdout, result.stdout
        else:
            assert result.returncode == 0 and b"Success" in result.stdout, result.stdout
            installed[package] = apk.read_bytes()
    path = shell("pm", "path", package)
    assert re.fullmatch(r"package:/data/app/[A-Za-z0-9~_./+=-]+/base\.apk", path), path
    assert adb("exec-out", "cat", path[8:]).stdout == installed[package]
    start = shell("am", "start", "-W", "-n", package + activity,
                  *(["--es", "seed", nonce] if fresh else []))
    assert "Status: ok" in start, start
    pid = shell("pidof", package)
    assert pid.isdecimal() and pid not in pids, pid
    pids.add(pid)
    # Cross-check independent package manager and running-process observations
    # in this one-use test fixture. No access to private application files.
    details = shell("dumpsys", "package", package)
    ids = re.findall(r"(?m)^[ \t]*(userId|appId)=([0-9]+)[ \t]*$", details)
    owners = re.findall(r"(?m)^[ \t]*User 0: ([^\n]+)", details)
    stamps = re.findall(r"(?m)^[ \t]*firstInstallTime=([^\r\n]+)", details)
    print("Identity", [k for k, _ in ids], "users", len(owners), "stamps", len(stamps),
          "inode", any("ceDataInode=" in record for record in owners), flush=True)
    assert len(ids) == len(owners) == len(stamps) == 1
    assert "installed=true" in owners[0].split()
    uid = int(ids[0][1])
    assert 10000 <= uid <= 19999
    # pm filters by substring, so the base name can return both installs.
    listed = shell("pm", "list", "packages", "-U", "--user", "0", package).splitlines()
    assert [row for row in listed if row.startswith(f"package:{package} ")] == [f"package:{package} uid:{uid}"]
    assert shell("ps", "-o", "UID", "-p", pid).split() == ["UID", str(uid)]
    for _ in range(30):
        logs = shell("logcat", "-d", "-v", "raw", "-s", "RetentionCheck:I")
        match = re.search(r"^observed " + pid + r" ([0-9]+) ([0-9]+) ([0-9a-f]{64})$", logs, re.M)
        if match:
            break
        sleep(.3)
    assert match, "missing receipt"
    first = int(match[1])
    assert first > 0 and int(match[2]) == len(raw) and match[3] == sha256(raw).hexdigest()
    identity = (uid, stamps[0], first)
    if fresh:
        owners_by_package[package] = identity
    assert owners_by_package[package] == identity
    print("PASS", package, name or "reopen", rejection or "retained", uid, pid, first, len(raw), match[3][:12],
          "active APK", sha256(installed[package]).hexdigest()[:12], flush=True)
    receipt(pid, expected)
    shell("am", "force-stop", package)
    return expected


for name, rejection in [("baseline", None), ("equal", None),
                        ("older", "INSTALL_FAILED_VERSION_DOWNGRADE"),
                        ("unrelated", "INSTALL_FAILED_UPDATE_INCOMPATIBLE"), ("newer", None)]:
    expected = observe(primary, name, rejection)
package = primary
uid = owners_by_package[primary][0]

# Same package and database name. Only the WebView origin changes.
for alternate in [True, False]:
    start = shell("am", "start", "-W", "-n", package + activity,
                  "--ez", "control", str(alternate).lower())
    assert "Status: ok" in start, start
    pid = shell("pidof", package)
    assert pid.isdecimal() and pid not in pids
    pids.add(pid)
    assert shell("ps", "-o", "UID", "-p", pid).split() == ["UID", str(uid)]
    receipt(pid, "isolated" if alternate else expected)
    shell("am", "force-stop", package)
print("PASS isolated HTTPS and restored original HTTP database")

# Use the same WebView origin, database name, file name and Java namespace.
# The new package must start empty and retain its own bytes independently.
for name, reason in [("parallel", None), ("parallel-wrong", "INSTALL_FAILED_UPDATE_INCOMPATIBLE"),
                     ("parallel-update", None)]:
    observe(secondary, name, reason)
    assert owners_by_package[secondary][0] != uid
    observe(primary, None)
    observe(secondary, None)
    print("PASS isolated private files and WebView drafts after", name, flush=True)
