"""Check the Windows WebView2 editor with the same restart sequence as WKWebView."""
from argparse import ArgumentParser
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from run import ROOT, TEXT, clipboard_plan, receipt, require, scenarios, verify


def prepare(folder, source, history=False):
    dest = folder / "assets"
    dest.mkdir()
    for name in ("editor.js", "probe.js", "licenses.md", "index.html"):
        shutil.copyfile(source / name, dest / name)
    if history:
        # Run the pinned four-step draft check after direct cancellation.
        # Windows does not use the Android activity resume bridge.
        probe = dest / "probe.js"
        body = probe.read_text(encoding="utf-8")
        guard = 'if (mode === "ime-resume-cancel") await checkHistory(restored);'
        require(body.count(guard) == 1, "Unexpected history fixture")
        probe.write_text(body.replace(guard, "await checkHistory(restored);"), encoding="utf-8")
    driver = (ROOT / "driver.js").read_text()
    endpoint = "window.webkit.messageHandlers.checkpoint"
    require(driver.count(endpoint) == 1, "Unknown event bridge")
    (folder / "driver.js").write_text(driver.replace(endpoint, "window.chrome.webview"))
    for path in (dest / "editor.js", dest / "probe.js", folder / "driver.js"):
        print(path.name, sha256(path.read_bytes()).hexdigest(), flush=True)


def retain_host(pid, pids, handles, api):
    # Keep the terminated process object referenced until this sequence
    # finishes. Otherwise Windows can reuse its PID for a later launch.
    require(pid not in pids, "Expected a new editor process")
    handle = api.OpenProcess(api.SYNCHRONIZE, False, pid)
    handles.callback(api.CloseHandle, handle)
    pids.add(pid)


def stop_host(process, browser, api):
    # The app and the out-of-process WebView2 storage engine have different
    # lifetimes. Wait on the exact browser handle acquired before app death.
    try:
        process.kill()
        process.wait(timeout=15)
        if browser is not None:
            require(api.WaitForSingleObject(browser, 30000) == api.WAIT_OBJECT_0,
                    "WebView2 still owns the test profile")
    finally:
        if browser is not None:
            api.CloseHandle(browser)


def clear_profile(profile):
    for attempt in range(60):
        try:
            shutil.rmtree(profile)
            return
        except OSError as error:
            # Sharing violations and late cache writes can outlive the browser.
            if getattr(error, "winerror", None) not in (5, 32, 145) or attempt == 59:
                raise
            sleep(0.5)


def windows_plan(merge_stall, ime):
    # Run before merge, whose last recovery intentionally retains its draft.
    ordinary = scenarios(merge_stall)
    if not ime:
        return ordinary
    selected = ["ready", "selected", "saved-1", "held-phonetic", "held-candidate"]
    original = receipt(TEXT[:-1])
    return [
        ("ime-stop", selected), ("recover", [original]),
        ("ime-cancel", selected + ["restored-selection"]), ("recover", [original]),
        ("ime", ["ready", "saved-1", "held-phonetic", "held-candidate", "saved-2"]),
        ("recover", [receipt(TEXT[:-1] + "妳📝".encode())]),
        *ordinary,
    ]


def history_plan():
    return [
        ("ime-history", ["ready", "selected", "saved-1", "held-phonetic", "held-candidate",
                         "restored-selection", "undone", "redone", "typed", "typed-undone"]),
        ("recover", [receipt(TEXT[:-1])]),
    ]


def field_plan():
    plan = []
    for mode, result in (("ime", "confirmed"), ("ime-cancel", "cancelled")):
        events = []
        for name in ("name", "message", "account"):
            events.extend(["saved-1", "held-phonetic", "held-candidate", f"{result}-{name}"])
        plan.append((mode, events))
    for kind in ("input", "textarea"):
        for action in ("undo", "redo"):
            plan.append((f"hidden-{kind}-{action}", [action, "blocked", "undone", "redone"]))
    return plan


def large_plan():
    # The pinned Markdown fixture replaces three ASCII bytes with ten UTF-8 bytes.
    plan = []
    for size, digest in (
        (100_000, "90eb524ae88e000875bce6cc741f508f936c0664c4d0b2a512689a6303c063c2"),
        (1_000_000, "4a78b1c1234fb1387f21575698049044152d5ea7cea0b7f9507f146f2e7916d1"),
        (10_000_000, "df52083981ba2b0cf4a259a5c23a4c84ecfe50adbd11e48568ca3dedbd7805da"),
    ):
        plan.append((f"large-{size}", ["opened-ms", "scrolled", "saved-large"]))
        plan.append(("recover", [f"recovered-{size + 7}-{digest}"]))
    return plan


def run(source, merge_stall=False, ime=False, clipboard=False, history=False, fields=False, large=False):
    import _winapi

    with TemporaryDirectory() as temp, ExitStack() as handles:
        folder = Path(temp)
        if fields:
            (folder / "assets").mkdir()
            shutil.copyfile(source / "fields.html", folder / "assets" / "index.html")
            (folder / "driver.js").write_text("")
        else:
            prepare(folder, source, history)
        project = folder / "windows"
        project.mkdir()
        for name in ("Probe.csproj", "Program.cs"):
            shutil.copyfile(ROOT / "windows" / name, project / name)
        subprocess.run(["dotnet", "build", "-warnaserror:MSB3277", "-c", "Release", "-o", str(folder / "bin")],
                       cwd=project, check=True, timeout=240)
        binary = folder / "bin/Probe.exe"
        pids = set()
        versions = set()
        browsers = []
        if fields:
            plan = field_plan()
        elif large:
            plan = large_plan()
        elif history:
            plan = history_plan()
        else:
            plan = clipboard_plan() if clipboard else windows_plan(merge_stall, ime)
        for number, (mode, events) in enumerate(plan, 1):
            report = folder / f"events-{number}.json"
            expected = ["windows", *events]
            with subprocess.Popen([binary, folder, mode, report]) as process:
                browser = None
                try:
                    pid = process.pid
                    retain_host(pid, pids, handles, _winapi)
                    deadline = monotonic() + 60
                    data = None
                    while monotonic() < deadline:
                        require(process.poll() is None, "Unexpected WebView2 app exit")
                        if report.exists():
                            data = json.loads(report.read_bytes())
                            if data.get("browserPid") and browser is None:
                                require(data["pid"] == pid and data["browserPid"] != pid, "Invalid browser owner")
                                browser = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, data["browserPid"])
                                browsers.append(data["browserPid"])
                            if mode.startswith("large-") and len(data["events"]) > 1 and expected[1] == "opened-ms":
                                opened = data["events"][1]
                                require(re.fullmatch("opened-ms-[0-9]+", opened), "Missing open time")
                                expected[1] = opened
                            if verify(data, pid, mode, expected):
                                require(browser is not None and data["browserPid"] == browsers[-1],
                                        "Missing or changed browser")
                                break
                        sleep(0.15)
                    else:
                        raise RuntimeError("Timeout at {}: {}".format(mode, data))
                finally:
                    stop_host(process, browser, _winapi)
            require(verify(json.loads(report.read_bytes()), pid, mode, expected), "Missing final event")
            version = Path(str(report) + ".version").read_text()
            require(re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", version), "Invalid WebView2 version")
            versions.add(version)
            print("PASS", "windows", number, mode, pid, *expected[1:], flush=True)
        require(len(versions) == 1, "WebView2 changed during the run")
        print("WebView2 version", versions.pop())
        clear_profile(folder / "profile")
        print("WebView2 exited", *browsers, flush=True)
    print("COMPLETE", "windows", len(pids))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path)
    parser.add_argument("--merge-stall", action="store_true", help="Interrupt the second merge save and block reads")
    parser.add_argument("--ime", action="store_true", help="Check interrupted, cancelled and committed input")
    parser.add_argument("--ime-history", action="store_true", help="Check saved undo and redo after cancellation")
    parser.add_argument("--ime-fields", action="store_true", help="Check button activation across forms")
    parser.add_argument("--large", action="store_true", help="Reopen mixed Markdown after both processes exit")
    parser.add_argument("--disposable-clipboard", action="store_true",
                        help="Run only cut/undo/redo/paste and recovery on a disposable host")
    args = parser.parse_args()
    if args.large and (args.ime_fields or args.merge_stall or args.ime or args.disposable_clipboard or args.ime_history):
        parser.error("Use a separate profile for large draft checks")
    if args.ime_fields and (args.merge_stall or args.ime or args.disposable_clipboard or args.ime_history):
        parser.error("Use a separate profile for form checks")
    if args.disposable_clipboard and (args.merge_stall or args.ime):
        parser.error("Use a separate profile for clipboard checks")
    if args.ime_history and (args.merge_stall or args.ime or args.disposable_clipboard):
        parser.error("Use a separate profile for history checks")
    run(args.assets.resolve(), args.merge_stall, args.ime, args.disposable_clipboard, args.ime_history,
        args.ime_fields, args.large)
