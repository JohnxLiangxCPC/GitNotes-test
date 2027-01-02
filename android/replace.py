"""Only a fresh disposable CI emulator. No user device or Git Notes package."""
from pathlib import Path
from hashlib import sha256
from io import BytesIO
import re
import secrets
import subprocess
import sys
from time import monotonic, sleep
import xml.etree.ElementTree as ET
from zipfile import ZIP_STORED, ZipFile

from avd_session import check_session

if not __debug__:
    raise RuntimeError("checks required")
directory = Path(sys.argv[1])
primary = "dev.example.probe"
secondary = primary + ".parallel"
middle = primary + ".skip"
target = int((directory / "target-version").read_text(encoding="ascii"))
versions = {f"v{code}": f"{primary}.v{code}" for code in range(1003, target)}
control = primary + ".control"
sources = (primary, secondary, middle, *versions.values())
fixtures = sources + ((control,) if sys.argv[2] == "35" else ())
activity = "/" + primary + ".Check"


def adb(*args, check=True):
    return subprocess.run(["adb", "-s", "emulator-5580", *args], check=check,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)


def shell(*args):
    return adb("shell", *args).stdout.decode().strip()


assert shell("getprop", "ro.kernel.qemu") == "1"
assert shell("getprop", "ro.build.version.sdk") == sys.argv[2]
abi, page = {"35": ("arm64-v8a", "4096"), "36": ("x86_64", "16384")}[sys.argv[2]]
assert shell("getprop", "ro.product.cpu.abi") == "x86_64"
assert abi in shell("getprop", "ro.product.cpu.abilist").split(",")
assert shell("getconf", "PAGE_SIZE") == page
server = check_session(shell)
packages = shell("pm", "list", "packages", "-u").splitlines()
assert "package:android" in packages and all("package:" + p not in packages for p in fixtures)
system = shell("pm", "list", "packages", "-s", "documentsui").splitlines()
documents, = [p for p in ("com.android.documentsui", "com.google.android.documentsui") if "package:" + p in system]
print("Page size", shell("getconf", "PAGE_SIZE"), flush=True)

def receipt(pid, expected, *, reopened=False):
    for _ in range(90):
        logs = shell("logcat", "-d", "-v", "raw", "-s", "StorageProbe:I")
        if reopened:
            # The initial read has the same PID and digest. Only a fresh result counts.
            before, logs = re.split(r"^closed " + pid + r"$", logs, flags=re.M)
            assert [line.split(" ", 2)[2] for line in before.splitlines()
                    if line.startswith(pid + " ")] == [expected]
        matches = re.findall(r"^" + pid + r" ([0-9.]+) (.*)$", logs, re.M)
        if matches:
            (version, result), = matches
            assert result == expected, result
            print('WebView', version, 'PID', pid, expected, flush=True)
            return
        sleep(.4)
    raise RuntimeError("Missing WebView receipt")

seeds = {p: secrets.token_hex(16) for p in fixtures}
assert len(set(seeds.values())) == len(fixtures)
installed, owners_by_package = {}, {}
pids = set()
copies = {}


def note(package):
    return ("\ufeff# 日記 🌱  \r\n\r\n" + seeds[package] + "\r\ne\u0301\t  ").encode()


def hierarchy():
    # /dev/tty requires an allocated terminal even on a headless runner.
    xml = adb("shell", "-tt", "uiautomator", "dump", "/dev/tty", check=False).stdout
    if b"<hierarchy" in xml and b"</hierarchy>" in xml:
        return ET.fromstring(xml[xml.index(b"<hierarchy"):xml.index(b"</hierarchy>") + len(b"</hierarchy>")])


def focused_window():
    windows = shell("dumpsys", "window", "displays")
    focus = re.findall(r"^\s*mCurrentFocus=(.+)$", windows, re.M)
    return focus[0] if len(focus) == 1 else ""


def anr_process(focus):
    # Never print arbitrary window titles or the UI hierarchy.
    process = re.fullmatch(r"Window\{[\da-fA-F]+ u0 Application Not Responding: "
                           r"((?:com\.android|com\.google\.android|dev\.example)\.[\w.:]+)\}", focus)
    return process[1] if process else "unclassified"


def wait_for_system(focus):
    if "Application Not Responding" not in focus:
        return False
    process = anr_process(focus)
    if process == "com.google.android.apps.nexuslauncher" and sys.argv[2] == "35":
        # Check the image's system packages and actual HOME resolution. A
        # similar name, an installed test APK or a secondary user cannot qualify.
        system_apps = shell("pm", "list", "packages", "-s", "--user", "0", process)
        home = shell("cmd", "package", "resolve-activity", "--brief", "--user", "0",
                     "-a", "android.intent.action.MAIN", "-c", "android.intent.category.HOME")
        if ("package:" + process not in system_apps.splitlines()
                or not home.splitlines() or not home.splitlines()[-1].startswith(process + "/")):
            raise RuntimeError("Unexpected launcher identity during ANR")
    elif process not in ("com.android.launcher3", "com.android.systemui"):
        raise RuntimeError(f"Unexpected ANR on test AVD: {process}")
    tree = hierarchy()
    if tree is None:
        return False
    buttons = [n for n in tree.iter("node") if n.get("package") == "android"
               and n.get("resource-id") == "android:id/aerr_wait" and n.get("text") == "Wait"
               and n.get("enabled") == "true" and n.get("clickable") == "true"]
    if len(buttons) != 1:
        return False
    bounds = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", buttons[0].get("bounds", ""))
    if not bounds:
        return False
    x, y, right, bottom = map(int, bounds.groups())
    if x >= right or y >= bottom or focused_window() != focus:
        return False
    print("Waiting once for AVD", process, flush=True)
    shell("input", "tap", str((x + right) // 2), str((y + bottom) // 2))
    return True


def check_fallback(package, pid, expected):
    deadline = monotonic() + 30
    read_tree = saw_package = waited = False
    while True:
        alive = adb("shell", "pidof", package, check=False).stdout.strip() == pid.encode()
        logs = shell("logcat", "-d", "-v", "raw", "-s", "StorageProbe:I").splitlines()
        terminated, attached = (logs.count(label + pid) for label in ("terminated ", "fallback "))
        assert terminated <= 1 and attached <= 1
        if not alive or monotonic() >= deadline:
            focus = focused_window()
            focused = (" " + package + "/") in focus
            anr = "Application Not Responding" in focus
            raise RuntimeError(f"Missing native fallback: {alive=} {terminated=} {attached=} "
                               f"{read_tree=} {saw_package=} {focused=} {anr=}")
        # Do not start UI automation between termination and the native callback.
        if not (terminated and attached):
            sleep(.25)
            continue
        tree = hierarchy()
        if tree is None:
            continue
        read_tree = True
        nodes = [n for n in tree.iter("node") if n.get("package") == package]
        saw_package |= bool(nodes)
        if not nodes and not waited:
            waited = wait_for_system(focused_window())
            continue
        panels = [n for n in nodes if n.get("class") == "android.widget.TextView"
                  and n.get("text") == "renderer stopped " + pid and n.get("enabled") == "true"
                  and n.get("clickable") == "true"]
        if not panels:
            continue
        panel, = panels
        assert not any(n.get("class") == "android.webkit.WebView" for n in nodes)
        assert shell("pidof", package) == pid
        logs = shell("logcat", "-d", "-v", "raw", "-s", "StorageProbe:I").splitlines()
        for label in ("terminated ", "fallback "):
            assert logs.count(label + pid) == 1
        assert [s.split(" ", 2)[2] for s in logs if s.startswith(pid + " ")] == [expected]
        print("PASS renderer stopped mid-write, host survived", package, pid, flush=True)
        return panel


def close_and_reopen(package, pid, expected, panel):
    x, y, right, bottom = map(int, re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]",
                                                panel.get("bounds", "")).groups())
    assert x < right and y < bottom and shell("pidof", package) == pid
    assert " " + package + "/" in focused_window()
    shell("input", "tap", str((x + right) // 2), str((y + bottom) // 2))
    for _ in range(60):
        if "closed " + pid in shell("logcat", "-d", "-v", "raw", "-s", "StorageProbe:I").splitlines():
            break
        sleep(.25)
    else:
        raise RuntimeError("Interrupted activity did not finish")
    assert shell("pidof", package) == pid
    start = shell("am", "start", "-W", "-n", package + activity)
    assert "Status: ok" in start, start
    receipt(pid, expected, reopened=True)
    assert shell("pidof", package) == pid and " " + package + "/" in focused_window()
    check_session(shell, server)
    print("PASS same-process recovery after closing native fallback", package, pid, flush=True)


def select(package, filename, expected, internal=False, *, interrupt=False):
    save = expected in ("saved", "lock-failed")
    assert not interrupt or (package, expected) in ((secondary, "cancelled"), (middle, "copied"))
    operation = secrets.token_hex(8)
    args = ["-n", package + activity, "--es", "picker", filename if save else "open",
            "--es", "operation", operation, "--es", "documents", documents]
    if internal:
        args.extend(["--ez", "internal", "true"])
    assert "Status: ok" in shell("am", "start", "-W", *args)
    # Once DocumentsUI has opened, Android can already have reclaimed the caller.
    logs = shell("logcat", "-d", "-v", "raw", "-s", "RetentionCheck:I")
    owner = str(owners_by_package[package][0])
    pid, = re.findall(rf"^launch {operation} {owner} ([1-9][0-9]*)$", logs, re.M)
    assert pid not in pids
    pids.add(pid)

    def caller_absent():
        probe = adb("shell", "pidof", package, check=False)
        if probe.returncode == 1 and not probe.stdout.strip():
            return True
        assert probe.returncode == 0 and probe.stdout.strip() == pid.encode()
        return False

    absent = caller_absent()
    sent = roots = waited = False
    backs = 0
    labels, packages = [], set()
    for _ in range(30):
        sleep(.5)
        tree = hierarchy()
        if tree is None:
            continue
        packages.update(n.get("package") for n in tree.iter("node"))
        # The picker can outlive the launching process or its log buffer.
        # Only the calling activity displays the result of this operation.
        result = [n.get("text") for n in tree.iter("node")
                  if n.get("package") == package and n.get("text", "").startswith("picker ")]
        if result:
            current = shell("pidof", package)
            assert current.isdecimal() and (current == pid or current not in pids)
            if save:
                logs = shell("logcat", "-d", "-v", "raw", "-s", "RetentionCheck:I")
                checks = [line for line in logs.splitlines() if line.startswith("locks " + current + " ")]
                print("Documents" if internal else "Downloads", checks, flush=True)
                assert len(checks) == 1 and checks[0].split()[2] == expected_abi(package)
                if expected == "lock-failed":
                    assert not internal and package == primary and abi == "arm64-v8a"
                    assert checks == [f"locks {current} arm64-v8a same=1,1 flock=38,38 ofd=38,-1,-1"]
            assert sent and result == [f"picker {operation} {pid} {expected}"], "Unexpected picker result"
            assert not interrupt or absent
            assert not absent or current != pid
            assert shell("ps", "-o", "UID", "-p", current).split() == ["UID", owner]
            pids.add(current)
            shell("am", "force-stop", package)
            print("PASS picker", expected, package, pid, current, flush=True)
            return
        if sent and (not backs or backs >= 3):
            continue
        nodes = [n for n in tree.iter("node") if n.get("package") == documents and n.get("enabled") == "true"]
        labels = [n.get("text") or n.get("content-desc") for n in nodes]
        if not nodes or expected == "cancelled" or interrupt:
            focus = focused_window()
            if not nodes or " " + documents + "/" not in focus:
                # A system ANR may cover DocumentsUI. Never count Wait as a
                # picker action or reuse the obscured hierarchy for a tap.
                if not waited and not sent:
                    waited = wait_for_system(focus)
                labels = [anr_process(focus)] + [n.get("resource-id") for n in tree.iter("node") if n.get("resource-id")][:12]
                continue
        if interrupt and not absent:
            # Reclaim only the background fixture. Force-stop would destroy
            # the task, including the outstanding picker result.
            shell("am", "kill", "--user", "0", package)
            for _ in range(20):
                sleep(.25)
                if caller_absent():
                    absent = True
                    break
            assert absent, "Picker caller still alive"
            continue
        if expected == "cancelled":
            # Back may only dismiss a transient picker surface. Recheck the
            # hierarchy and focused window before each additional key event.
            shell("input", "keyevent", "BACK")
            backs += 1
            sent = True
            continue
        if save:
            if filename not in labels and filename[:-4] not in labels:
                continue
            target = "save"
        elif filename in labels:
            target = filename
        else:
            target = "downloads" if roots else "show roots"
        matches = [n for n, label in zip(nodes, labels) if label and label.lower() == target]
        if len(matches) != 1:
            continue
        x, y, right, bottom = map(int, re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]",
                                                    matches[0].get("bounds")).groups())
        assert x < right and y < bottom
        shell("input", "tap", str((x + right) // 2), str((y + bottom) // 2))
        roots = target == "show roots"
        sent = save or target == filename
    if not packages:
        raise RuntimeError("No Android UI hierarchy received")
    raise RuntimeError(f"Missing {expected} receipt, tapped={sent}, packages={packages}, picker labels={labels}")


def expected_abi(package):
    return "x86_64" if package == control else abi


def save_zip(package, internal=False):
    filename = "p" + secrets.token_hex(4) + ".zip"
    path = ("/sdcard/Documents/" if internal else "/sdcard/Download/") + filename
    assert shell("test", "!", "-e", path) == ""
    select(package, filename, "saved", internal)
    archive = adb("exec-out", "cat", path).stdout
    with ZipFile(BytesIO(archive)) as z:
        assert z.namelist() == ["日記.md"] and z.getinfo("日記.md").compress_type == ZIP_STORED
        assert z.read("日記.md") == note(package)
    return filename, path, archive


def observe(package, name, rejection=None, *, interrupt=False, reinstall=False, warm=False):
    assert not warm or (interrupt and name is None)
    abi = expected_abi(package)
    nonce = seeds[package]
    raw = note(package)
    draft = ("\ufeff# 草稿 🌙  \r\n" + nonce + "\r\ne\u0301\t  ").encode()
    sibling = ("\ufeff# 副本 🌙  \r\n" + nonce + "\r\ne\u0301\t  ").encode()
    assert draft != sibling and len(draft) == len(sibling)
    expected = f"restored {len(draft + sibling)} {sha256(draft + sibling).hexdigest()}"
    fresh = package not in installed
    if name:
        apk = directory / (name + ".apk")
        check_session(shell, server)
        result = adb("install", "--no-incremental", "-R" if fresh else "-r", str(apk), check=False)
        check_session(shell, server)
        if rejection:
            assert result.returncode and rejection.encode() in result.stdout, result.stdout
        else:
            assert result.returncode == 0 and b"Success" in result.stdout, result.stdout
            installed[package] = apk.read_bytes()
    path = shell("pm", "path", package)
    assert re.fullmatch(r"package:/data/app/[A-Za-z0-9~_./+=-]+/base\.apk", path), path
    assert adb("exec-out", "cat", path[8:]).stdout == installed[package]
    args = ["--es", "seed", nonce] if fresh else []
    if interrupt:
        assert not fresh
        args += ["--ez", "interrupt", "true"]
    start = shell("am", "start", "-W", "-n", package + activity, *args)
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
    assert len(ids) == len(owners) == len(stamps) == 1
    assert "installed=true" in owners[0].split()
    inode, = re.findall(r"\bceDataInode=([1-9][0-9]*)\b", owners[0])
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
    # A rejected update must still start the previous native library.
    version, = re.findall(r"(?m)^\s*versionCode=(\d+)\b", details)
    assert re.findall(r"(?m)^\s*primaryCpuAbi=(\S+)", details) == [abi]
    native = re.findall(r"^native " + pid + r" (\S+) (\d+) (\d+)$", logs, re.M)
    assert native == [(abi, version, page)], native
    print("PASS native load", abi, version, page, name or "reopen", flush=True)
    imported = re.findall(r"^private " + pid + r" ([0-9a-f]{64})$", logs, re.M)
    assert imported == ([copies[package]] if package in copies else []), "Unexpected ZIP after restart"
    first = int(match[1])
    assert first > 0 and int(match[2]) == len(raw) and match[3] == sha256(raw).hexdigest()
    identity = (uid, stamps[0], first, inode)
    if reinstall:
        # A reinstall may reset firstInstallTime. Keep the data owner and
        # directory checks, then require stable times on the next cold start.
        old_uid, _, _, old_inode = owners_by_package[package]
        assert not fresh and not rejection and name and (uid, inode) == (old_uid, old_inode)
        owners_by_package[package] = identity
    elif fresh:
        owners_by_package[package] = identity
        assert len({owner[0] for owner in owners_by_package.values()}) == len(owners_by_package)
    assert owners_by_package[package] == identity
    print("PASS", package, name or "reopen", rejection or "retained", uid, pid, first, len(raw), match[3][:12],
          "active APK", sha256(installed[package]).hexdigest()[:12], flush=True)
    receipt(pid, expected)
    if interrupt:
        panel = check_fallback(package, pid, expected)
        if warm:
            close_and_reopen(package, pid, expected, panel)
    shell("am", "force-stop", package)
    return expected


def interrupt_and_reopen(package):
    before = observe(package, None, interrupt=True)
    assert observe(package, None) == before
    print("PASS recovered committed draft after interrupted transaction", package, flush=True)


def interrupt_and_upgrade(package, update, rollback):
    # Do not launch the original release between renderer loss and replacement.
    before = observe(package, None, interrupt=True)
    assert observe(package, update) == before
    assert observe(package, rollback, "INSTALL_FAILED_VERSION_DOWNGRADE") == before
    print("PASS first recovery after interrupted write and upgrade", package, update, flush=True)


def check_home():
    # Boot completion can precede a responsive launcher on a fresh AVD.
    home = shell("am", "start", "-W", "-a", "android.intent.action.MAIN",
                 "-c", "android.intent.category.HOME")
    if "Status: ok" not in home:
        raise RuntimeError("AVD home activity did not start")
    check_session(shell, server)
    deadline = monotonic() + 30
    waited = False
    while monotonic() < deadline:
        focus = focused_window()
        if "Application Not Responding" in focus:
            if not waited:
                waited = wait_for_system(focus)
        elif re.fullmatch(r"Window\{[\da-fA-F]+ u0 (?:com\.google\.android\.apps\.nexuslauncher|"
                          r"com\.android\.launcher3)/[^ ]+\}", focus):
            check_session(shell, server)
            return
        sleep(.5)
    raise RuntimeError("AVD launcher never regained focus")


if sys.argv[2] == "35":
    check_home()

for name, rejection in [("baseline", None), ("equal", None),
                        ("older", "INSTALL_FAILED_VERSION_DOWNGRADE"),
                        ("unrelated", "INSTALL_FAILED_UPDATE_INCOMPATIBLE"), ("newer", None),
                        ("latest", None), ("newer", "INSTALL_FAILED_VERSION_DOWNGRADE")]:
    if name == "newer":
        interrupt_and_reopen(primary)
    expected = observe(primary, name, rejection)
interrupt_and_upgrade(primary, "current", "latest")
assert observe(primary, None, interrupt=True, warm=True) == expected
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

if control in fixtures:
    # Same API and Downloads provider, without the ARM translation layer.
    observe(control, "control")
    save_zip(control)

# Use the same WebView origin, database name, file name and Java namespace.
# The new package must start empty and retain its own bytes independently.
for name, reason in [("parallel", None), ("parallel-wrong", "INSTALL_FAILED_UPDATE_INCOMPATIBLE"),
                     ("parallel-current", None)]:
    if name == "parallel-current":
        interrupt_and_upgrade(secondary, name, "parallel-latest")
        interrupt_and_reopen(secondary)
    else:
        observe(secondary, name, reason)
    if name == "parallel":
        internal = abi == "arm64-v8a"
        if internal:
            # Verify the precise unsupported case on this translated image.
            # Never count a refused export as the required successful ZIP.
            refused = "p" + secrets.token_hex(4) + ".zip"
            empty = "/sdcard/Download/" + refused
            assert shell("test", "!", "-e", empty) == ""
            select(primary, refused, "lock-failed")
            assert shell("stat", "-c", "%s", empty) == "0"
            assert adb("exec-out", "cat", empty).stdout == b""
            observe(primary, None)
        filename, path, archive = save_zip(primary, internal)
        select(secondary, filename, "cancelled", internal)
        observe(secondary, None)
        select(secondary, filename, "cancelled", internal, interrupt=True)
        observe(secondary, None)
        select(secondary, filename, "copied", internal)
        copies[secondary] = sha256(archive).hexdigest()
    observe(primary, None)
    observe(secondary, None)
    assert adb("exec-out", "cat", path).stdout == archive
    if internal:
        assert shell("stat", "-c", "%s", empty) == "0"
        assert adb("exec-out", "cat", empty).stdout == b""
    print("PASS private ZIP after grant expiry, unchanged export after", name, flush=True)
    print("PASS isolated private files and WebView drafts after", name, flush=True)
# A separate installation starts at 1001 and shares the primary test signer.
observe(middle, "skip")
# Confirm the same export in a second installation after the picker outlives
# its caller. The private copy must survive grant expiry and replacement.
select(middle, filename, "copied", internal, interrupt=True)
copies[middle] = sha256(archive).hexdigest()
interrupt_and_upgrade(middle, "skip-current", "skip")
# Confirm first launch after replacement for every later source version.
for name, package in versions.items():
    observe(package, name)
    interrupt_and_upgrade(package, name + "-current", name)
for package in fixtures:
    observe(package, None)
assert adb("exec-out", "cat", path).stdout == archive
print("PASS recreated picker import, private copies and unchanged export after upgrade", flush=True)
print("PASS all", len(sources), "upgrade sources, rejected rollbacks and stable CE data directories", flush=True)

# Only this job's seeded sibling on the disposable emulator. A normal package
# listing can look clean even though the previous notes can still be restored.
before = observe(secondary, None)
check_session(shell, server)
assert shell("pm", "uninstall", "-k", secondary) == "Success"
check_session(shell, server)
active = shell("pm", "list", "packages", "--user", "0").splitlines()
retained = shell("pm", "list", "packages", "-u").splitlines()
assert "package:" + primary in active and "package:" + secondary not in active
assert "package:android" in retained and "package:" + secondary in retained
assert observe(secondary, "parallel-current", reinstall=True) == before
assert observe(secondary, None) == before
observe(primary, None)
assert adb("exec-out", "cat", path).stdout == archive
print("PASS retained sibling found only with -u, original note, drafts and ZIP restored without reseeding", flush=True)
check_session(shell, server)
print("PASS same system server and unlocked primary user across package changes", flush=True)
