"""Exercise only a fresh, isolated editor fixture APK on a dedicated AOSP emulator."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import time
from zipfile import ZipFile

PACKAGE = "dev.gitnotes.test.editor"
EXPECTED = "\ufeff# 測試 📝  \r\n\r\n中文 e\u0301\t  \r\nendab".encode()
IME_FINISH = {"ime": "saved-2", "ime-focus": "saved-2",
              "ime-home": "held-hidden", "merge-ime-home": "held-hidden", "ime-resume-cancel": "restored-selection",
              "ime-cancel": "restored-selection", "ime-stop": "held-candidate"}
LARGE = {f"large-{size}": size for size in (100_000, 1_000_000, 10_000_000)}
DISMISS = {"dismiss-escape": "KEYCODE_ESCAPE", "dismiss-button": "KEYCODE_ENTER"}
HIDDEN = {f"hidden-{tag}-{action}": key for tag in ("input", "textarea")
          for action, key in (("undo", "Z"), ("redo", "Y"))}
SCENARIOS = ("inspect", "background", "quota-close", "quota-retry", "merge", "merge-stall",
             "clipboard", "field-actions", "wrapped", *IME_FINISH, *LARGE, *DISMISS, *HIDDEN)


def receipt(data):
    return f"recovered-{len(data)}-{hashlib.sha256(data).hexdigest()}"


RECEIPT = receipt(EXPECTED)
PREVIOUS = receipt(EXPECTED.removesuffix(b"b"))


def require(ok, stage):
    if not ok:
        raise RuntimeError(f"Editor test failed at {stage}")


def check_absent(adb):
    packages = adb("shell", "pm", "list", "packages", "-u").splitlines()
    require("package:android" in packages and "package:" + PACKAGE not in packages, "clean install")


def confirm_install(output):
    lines = output.splitlines()
    require(lines.count("Success") == 1 and not any(
        "Failure" in line or "failed" in line.lower() for line in lines), "fresh installation")


def verify_install(adb, digest):
    package = adb("shell", "pm", "path", PACKAGE)
    match = re.fullmatch(r"package:(/data/app/(?:[A-Za-z0-9_.~=+-]+/)+base[.]apk)", package)
    require(match and not {".", ".."}.intersection(match[1].split("/")), "package location")
    path = match[1]
    require(adb("shell", "sha256sum", path).split() == [digest, path], "installed APK digest")


def launch(adb, recover, *, quota=False, merge=False, stall=False, ime="none", clipboard=False):
    status = adb("shell", "am", "start", "-W", "-n", PACKAGE + "/.EditorActivity",
                 "--ez", "recover", str(recover).lower(), "--ez", "quota", str(quota).lower(),
                 "--ez", "merge", str(merge).lower(), "--ez", "stall", str(stall).lower(),
                 "--es", "ime", ime, "--ez", "clipboard", str(clipboard).lower())
    require("Status: ok" in status.splitlines(), "activity launch")
    pid = adb("shell", "pidof", PACKAGE)
    require(re.fullmatch("[1-9][0-9]*", pid), "single activity process")
    return pid


def await_focus(adb, pid):
    # DOM focus may precede Android selecting the activity as input target.
    # Check the current window, not a historic focus notification.
    activity = re.escape(PACKAGE)
    window = rf"Window\{{[0-9a-fA-F]+ u0 {activity}/(?:{activity})?\.EditorActivity\}}"
    previous = None
    waited = set()
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        state = adb("shell", "dumpsys", "window", "displays")
        focus = re.findall(r"^\s*mCurrentFocus=(.+)$", state, re.MULTILINE)
        if os.environ.get("EDITOR_CI_FOCUS") and focus != previous:
            print("AVD focus", focus, flush=True)
            previous = focus
        if os.environ.get("EDITOR_CI_FOCUS") and tuple(focus) not in waited:
            from avd import wait_for_system
            if wait_for_system(adb, focus):
                waited.add(tuple(focus))
                time.sleep(1)
                continue
        if len(focus) == 1 and re.fullmatch(window, focus[0].strip()):
            require(adb("shell", "pidof", PACKAGE) == pid, "focused process")
            return
        time.sleep(0.3)
    raise RuntimeError("Editor activity lacks window focus")


def wait_for(adb, pid, expected, *, alternative=None):
    deadline = time.monotonic() + 45
    while True:
        marks = adb("logcat", "-d", "--pid=" + pid, "-v", "raw", "EditorFixture:I", "*:S")
        events = [s for s in marks.splitlines() if re.fullmatch("[a-z0-9-]{1,128}", s)]
        if any(item.startswith("failed-") for item in events):
            stages = adb("logcat", "-d", "--pid=" + pid, "-v", "raw", "EditorProgress:I", "*:S")
            raise RuntimeError(f"Activity reported failure: {events}, page stages {stages}")
        if expected in events or alternative in events:
            return events
        if time.monotonic() >= deadline or any(s.startswith("recovered-") for s in events):
            stages = adb("logcat", "-d", "--pid=" + pid, "-v", "raw", "EditorProgress:I", "*:S")
            raise RuntimeError(f"Missing {expected}, received {events}, page stages {stages}")
        time.sleep(0.3)


def verify_events(events, scenario="background"):
    expected = ["ready", "edited-1", "saved-1", "edited-2"]
    if scenario in IME_FINISH:
        expected = ["ready"]
        if scenario in ("ime-cancel", "ime-stop", "ime-home", "merge-ime-home", "ime-resume-cancel"):
            expected.append("selected")
        expected.extend(["saved-1", "held-phonetic", "held-candidate"])
        if scenario in ("ime-home", "merge-ime-home"):
            expected.append("hidden")
        if scenario == "ime-resume-cancel":
            expected.extend(["hidden", "held-hidden"])
            expected.extend(["undo-replacement", "restored-original"] if "undo-replacement" in events
                            else ["resumed-candidate", "restored-selection"])
            for stage in ("undone", "redone", "typed", "typed-undone"):
                if "finish-" + stage in events:
                    expected.append("finish-" + stage)
                expected.append(stage)
        if scenario == "ime-focus":
            dom = "dom-blurred" if "dom-blurred" in events else "dom-retained"
            expected.extend(["window-blurred", dom, "window-refocused"])
            expected.append("already-ended" if "already-ended" in events else "finish-composition")
        if scenario not in ("ime-stop", "ime-resume-cancel"):
            expected.append(IME_FINISH[scenario])
    elif scenario in DISMISS:
        expected = ["ready", "restored-selection", "saved-1"]
    elif scenario == "clipboard":
        expected = ["ready", "selected", "saved-1", "cut", "undone", "redone", "pasted"]
    elif scenario == "background":
        expected.extend(["pending-2", "saved-2"])
    elif scenario == "merge-stall":
        expected.extend(["body-queued", "quota-denied", "rollback-verified", "stopped-list",
                         "retained-list", "stopped-body", "retained-body", "memory-loaded", "saved-2"])
    elif scenario == "merge":
        expected.append("saved-2")
    else:
        expected.extend(["body-queued", "quota-denied", "storage-failed", "rollback-verified", "retry-ready"])
        if scenario == "quota-retry":
            expected.extend(["retry", "saved-2"])
    require(scenario in SCENARIOS and events == expected, f"{scenario} checkpoint order {events}")


def recovery_events(scenario):
    if scenario in DISMISS:
        return [receipt(("\ufeff" + "長行  \r\n" * 80 + "a").encode())]
    if scenario in LARGE:
        row = "## 中文 e\u0301  \r\n\r\n- one\r\n  - two\r\n\r\n| a | b |\r\n|---|---|\r\n| 1 | 2 |\r\n\r\n".encode()
        bom = "\ufeff".encode()
        count, pad = divmod(LARGE[scenario] - len(bom + b"\r\nend\t  "), len(row))
        return [receipt(bom + row * count + b"x" * pad + "\r\n新增📝\t  ".encode())]
    if scenario == "clipboard":
        return [receipt("\ufeff\t  \r\nenda# 測試 📝  \r\n\r\n中文 e\u0301".encode())]
    if scenario == "ime":
        return [receipt(EXPECTED.removesuffix(b"b") + "妳📝".encode())]
    if scenario == "ime-focus":
        return [receipt(EXPECTED.removesuffix(b"b") + "你".encode())]
    if scenario in ("merge", "merge-stall", "merge-ime-home"):
        saved = PREVIOUS if scenario == "merge-ime-home" else RECEIPT
        return ["scope-rejected", "previewed", "cancelled", "loaded-and-retained", saved]
    prior = ("quota-close", "ime-stop", "ime-cancel", "ime-home", "ime-resume-cancel")
    return [PREVIOUS if scenario in prior else RECEIPT]


def field_actions(adb):
    expected = ["ready", "field-focused", "phonetic-action", "candidate-action", "ended-action"]
    for tag in ("input", "textarea", "email"):
        for end in ("commit", "cancel"):
            mode = f"field-{tag}-{end}"
            pid = launch(adb, False, ime=mode)
            require(wait_for(adb, pid, "ready") == ["ready"], "initial field focus")
            await_focus(adb, pid)
            adb("shell", "input", "keyevent", "KEYCODE_A")
            require(wait_for(adb, pid, "ended-action") == expected, mode)
            adb("shell", "am", "force-stop", PACKAGE)
            require(adb("shell", f"pidof {PACKAGE}; echo status=$?") == "status=1", "field stop")
            print("PASS", mode, *expected, flush=True)


def hidden_history(adb, mode):
    pid = launch(adb, False, ime=mode)
    expected = ["ready"]
    require(wait_for(adb, pid, "ready") == expected, mode)
    for key, step in ((HIDDEN[mode], "blocked"), ("B", "typed"), ("Z", "undone"), ("Y", "redone")):
        await_focus(adb, pid)
        if key == "B":
            adb("shell", "input", "keyevent", "KEYCODE_B")
        else:
            adb("shell", "input", "keycombination", "KEYCODE_CTRL_LEFT", "KEYCODE_" + key)
        alternative = "blocked-retargeted" if step == "blocked" else None
        events = wait_for(adb, pid, step, alternative=alternative)
        expected.append(alternative if alternative and events[-1] == alternative else step)
        require(events == expected, mode)
    adb("shell", "am", "force-stop", PACKAGE)
    require(adb("shell", f"pidof {PACKAGE}; echo status=$?") == "status=1", mode)
    print("PASS", mode, pid, *expected, flush=True)


def exercise(adb, apk, scenario="background"):
    require(scenario in SCENARIOS, "test scenario")
    require(adb("shell", "getprop", "ro.kernel.qemu") == "1"
            and adb("shell", "getprop", "ro.product.cpu.abi") == "x86_64"
            and adb("shell", "getprop", "sys.boot_completed") == "1"
            and adb("shell", "am", "get-current-user") == "0"
            and adb("shell", "id", "-u") == "2000", "dedicated emulator")
    check_absent(adb)
    digest = hashlib.sha256(apk.read_bytes()).hexdigest()
    with ZipFile(apk) as archive:
        module = archive.read("assets/editor.js")
        require(module == apk.with_name("editor.js").read_bytes(), "embedded module")
    install = adb("install", "--no-incremental", "-R", "-t", "--user", "0", str(apk))
    confirm_install(install)
    verify_install(adb, digest)
    try:
        if scenario == "wrapped":
            pid = launch(adb, False, ime=scenario)
            events = wait_for(adb, pid, "previews-complete")
            expected = ["wrapped-14000", "wrapped-16384", "wrapped-32762", "horizontal"]
            require(len(events) == 5 and events[-1] == "previews-complete" and
                    all(re.fullmatch(name + r"-ms-[0-9]+", event)
                        for name, event in zip(expected, events[:-1], strict=True)), "wrapped previews")
            print("PASS", *events, flush=True)
            return
        if scenario == "field-actions":
            field_actions(adb)
            return
        if scenario in HIDDEN:
            hidden_history(adb, scenario)
            return
        if scenario == "inspect":
            from inspect_ui import observe
            observe(adb)
            return
        quota = scenario.startswith("quota-")
        merge = scenario in ("merge", "merge-stall")
        pid = launch(adb, False, quota=quota, merge=merge, stall=scenario == "merge-stall",
                     ime=scenario if scenario in IME_FINISH or scenario in LARGE or scenario in DISMISS else "none",
                     clipboard=scenario == "clipboard")
        if scenario not in LARGE:
            wait_for(adb, pid, "ready")
            await_focus(adb, pid)
            if scenario in DISMISS:
                adb("shell", "input", "keyevent", DISMISS[scenario])
                wait_for(adb, pid, "restored-selection")
                await_focus(adb, pid)
            adb("shell", "input", "keyevent", "KEYCODE_A")
            first_save = wait_for(adb, pid, "saved-1")
            await_focus(adb, pid)
        if scenario in ("ime-home", "merge-ime-home", "ime-resume-cancel"):
            verify_events(wait_for(adb, pid, "held-candidate"), "ime-stop")
            await_focus(adb, pid)
            adb("shell", "input", "keyevent", "KEYCODE_HOME")
            if scenario == "ime-resume-cancel":
                verify_events(wait_for(adb, pid, "held-hidden"), "ime-home")
                require(adb("shell", "pidof", PACKAGE) == pid, "background process")
                status = adb("shell", "am", "start", "-W", "--activity-single-top",
                             "-n", PACKAGE + "/.EditorActivity")
                require("Status: ok" in status.splitlines(), "resume activity")
                await_focus(adb, pid)
        if scenario in LARGE:
            events = wait_for(adb, pid, "saved-large")
        elif scenario in DISMISS:
            events = first_save
        elif scenario in IME_FINISH:
            events = wait_for(adb, pid, IME_FINISH[scenario],
                              alternative="undo-replacement" if scenario == "ime-resume-cancel" else None)
            if scenario == "ime-resume-cancel" and events[-1:] == ["undo-replacement"]:
                verify_events(events[:-1], "ime-home")
                await_focus(adb, pid)
                adb("shell", "input", "keycombination", "KEYCODE_CTRL_LEFT", "KEYCODE_Z")
                events = wait_for(adb, pid, "restored-original")
            if scenario == "ime-resume-cancel":
                for key, stage in [("Z", "undone"), ("Y", "redone"), ("B", "typed"), ("Z", "typed-undone")]:
                    await_focus(adb, pid)
                    if key == "B":
                        adb("shell", "input", "keyevent", "KEYCODE_B")
                    else:
                        adb("shell", "input", "keycombination", "KEYCODE_CTRL_LEFT", "KEYCODE_" + key)
                    events = wait_for(adb, pid, stage)
            require(adb("shell", "pidof", PACKAGE) == pid, "original process before stop")
        elif scenario == "clipboard":
            for key, stage in [("X", "cut"), ("Z", "undone"), ("Y", "redone"), ("V", "pasted")]:
                await_focus(adb, pid)
                adb("shell", "input", "keycombination", "KEYCODE_CTRL_LEFT", "KEYCODE_" + key)
                events = wait_for(adb, pid, stage)
        elif merge:
            adb("shell", "input", "keyevent", "KEYCODE_B")
            events = wait_for(adb, pid, "saved-2")
        elif quota:
            adb("shell", "input", "keyevent", "KEYCODE_B")
            events = wait_for(adb, pid, "retry-ready")
            verify_events(events, "quota-close")
            if scenario == "quota-retry":
                await_focus(adb, pid)
                adb("shell", "input", "keyevent", "KEYCODE_ENTER")
                events = wait_for(adb, pid, "saved-2")
        else:
            adb("shell", "input", "keyevent", "KEYCODE_B", "KEYCODE_HOME")
            events = wait_for(adb, pid, "saved-2")
        print("Edit phase", scenario, events, flush=True)
        if scenario in ("ime-home", "merge-ime-home", "ime-resume-cancel"):
            progress = adb("logcat", "-d", "--pid=" + pid, "-v", "raw", "EditorProgress:I", "*:S")
            print("WebView events", [mark for mark in progress.splitlines() if mark.startswith("input:")],
                  flush=True)
        if scenario in LARGE:
            require(len(events) == 3 and re.fullmatch("opened-ms-[0-9]+", events[0])
                    and events[1:] == ["scrolled", "saved-large"], "large document checkpoints")
        else:
            verify_events(events, scenario)
        adb("shell", "am", "force-stop", PACKAGE)
        require(adb("shell", f"pidof {PACKAGE}; echo status=$?") == "status=1", "force stop")
        second = launch(adb, True, merge=merge, ime=scenario if scenario == "merge-ime-home" else "none")
        require(second != pid, "new process")
        expected = recovery_events(scenario)
        require(wait_for(adb, second, expected[-1]) == expected, "recovered bytes")
        print("Recovery phase", scenario, expected, flush=True)
    finally:
        verify_install(adb, digest)
        require(adb("uninstall", PACKAGE) == "Success", "clean uninstall")
        check_absent(adb)
    print("PASS editor restart, exact Markdown and clean uninstall")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True)
    parser.add_argument("apk", type=Path)
    parser.add_argument("--scenario", choices=SCENARIOS, default="background")
    parser.add_argument("--disposable-clipboard", action="store_true",
                        help="Allow the clipboard scenario to replace this test emulator's clipboard")
    args = parser.parse_args()
    require((args.scenario == "clipboard") == args.disposable_clipboard, "clipboard opt-in")
    require(re.fullmatch(r"emulator-[0-9]+", args.serial), "emulator serial")

    def adb(*commands):
        result = subprocess.run(["adb", "-s", args.serial, *commands], text=True,
                                stdout=subprocess.PIPE, timeout=90, check=True,
                                stderr=subprocess.STDOUT if commands[0] == "install" else None)
        return result.stdout.strip()

    exercise(adb, args.apk, args.scenario)
