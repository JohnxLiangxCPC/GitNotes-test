"""Build an isolated WKWebView editor app and check storage across host-driven stops."""
from argparse import ArgumentParser
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import platform
import plistlib
import re
from secrets import token_hex
import shutil
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic, sleep

ROOT = Path(__file__).resolve().parent
TEXT = "\ufeff# 測試 📝  \r\n\r\n中文 e\u0301\t  \r\nendab".encode()
EDIT = ["ready", "edited-1", "saved-1", "edited-2"]
DENIED = EDIT + ["body-queued", "quota-denied", "storage-failed", "rollback-verified", "retry-ready"]


def receipt(body):
    return "recovered-{}-{}".format(len(body), sha256(body).hexdigest())


# Each non-merge recovery verifies and then removes the single durable record.
# The last two launches must both be able to load the same retained merge draft.
RESUME = ["scope-rejected", "previewed", "cancelled", "loaded-and-retained", receipt(TEXT)]
PLAN = [
    ("edit", EDIT + ["saved-2"]), ("recover", [receipt(TEXT)]),
    ("quota", DENIED), ("recover", [receipt(TEXT[:-1])]),
    ("retry", DENIED + ["retry", "saved-2"]), ("recover", [receipt(TEXT)]),
    ("merge", EDIT + ["saved-2"]), ("resume", RESUME), ("resume", RESUME),
]


# Keep normal saving as a separate control. The last two launches should
# find the exact same revision whether it was saved directly or retried.
STALL = EDIT + ["body-queued", "quota-denied", "rollback-verified", "stopped-list",
                "retained-list", "stopped-body", "retained-body", "memory-loaded", "saved-2"]


def clipboard_plan():
    # Move the first multiline selection after the original last line.
    text = "\ufeff\t  \r\nenda# 測試 📝  \r\n\r\n中文 e\u0301".encode()
    return [
        ("clipboard", ["ready", "selected", "saved-1", "cut", "undone", "redone", "format-verified", "pasted"]),
        ("recover", [receipt(text)]),
    ]


def transport_plan():
    # The old public editor consumes only the precomposed plain text.
    # Verify the different custom representation separately in the paste event.
    body = "\ufeff\t  \r\nenda# 測試 📝  \r\n\r\n中文 \u00e9".encode()
    return [
        ("clipboard", ["ready", "selected", "saved-1", "cut", "undone", "redone", "distinct-formats", "pasted"]),
        ("recover", [receipt(body)]),
    ]


def cancellation_plan(appkit=False):
    expected = TEXT.removesuffix(b"ab") + "📝".encode()
    return [
        ("cancelmarked", ["append-emoji", "undo-ok", "begin-mark", "cancel-mark", "empty-end",
                          *(["restored-before-frame"] if appkit else []),
                          "redo-before-frame", "undo-restored", "redo-ok", "saved-after-cancel"]),
        ("recover", [receipt(expected)]),
    ]


def scenarios(merge_stall):
    return [("merge-stall", STALL) if merge_stall and mode == "merge" else (mode, events)
            for mode, events in PLAN]


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def output(*args, timeout=90):
    return subprocess.check_output(args, timeout=timeout, text=True).strip()


def assets(source, dest, transport=False, *, appkit=False):
    for name in ("index.html", "editor.js", "licenses.md"):
        shutil.copyfile(source / name, dest / name)
    shutil.copyfile(ROOT / "driver.js", dest / "driver.js")
    # Only adapt the temporary copy of the existing public editor.
    editor = dest / "editor.js"
    require(sha256(editor.read_bytes()).hexdigest() ==
            "4cea3d4e27a1c96bf44289fa8977ab480f964e0cc59a6874d0db34ee23741891",
            "Unexpected public fixture version")
    body = editor.read_text()
    start = body.index("function Oy(e, n, i) {")
    end = body.index("let d, f = t(u.contentDOM);", start)
    tail = body.index("let p = /* @__PURE__ */ new WeakSet();", end)
    head = body[start:end]
    marker = "Sy.of(Ty()),"
    require(head.count(marker) == 1, "Expected the original editor extensions")
    head = head.replace(marker, marker + """
            I.domEventObservers({
                keydown(event) {
                    if (!event.isComposing && event.keyCode !== 229)
                        finishCancellation?.();
                },
            }),
            restoreHistory.of([]),""")
    head = head.replace("{", "{ const restoreHistory = new Fe(); let finishCancellation;", 1)
    # Reuse the bundled view, text model, history field and input target.
    control = (ROOT / "history.js").read_text()
    require("function ds(e, t, n) {\n\treturn gs(us(e.state), t, e, n);" in body,
            "Expected the pinned runScopeHandlers implementation")
    editor.write_text(body[:start] + head +
                      "{ const view = u, Text = C, historyField = nf, compositionTarget = t, runScopeHandlers = ds;\n" +
                      control + "}\n" + body[tail:])
    js = (source / "probe.js").read_text()
    start = js.index("async function receipt(source) {")
    end = js.index("\n}", start)
    require("crypto.subtle.digest" in js[start:end] and "report(" in js[start:end], "Unknown receipt")
    js = js[:start] + """async function receipt(source) {
  window.webkit.messageHandlers.digest.postMessage(source);""" + js[end:]
    # A web page alone cannot reliably request initial input focus on iOS.
    # The host focuses the mounted field, then the original checks still run.
    marker = '  view.focus();\n  for (let i = 0;'
    require(js.count(marker) == 1, "Unknown focus step")
    js = js.replace(marker, '  requestFocus();\n' + marker)
    js = js.replace('  input.focus();', '  requestFocus();\n  await until(() => document.activeElement === input);\n  input.focus();')
    # The native focus request may reset WebKit's DOM caret. Set the
    # clipboard fixture's initial selection only after the focus handoff.
    start = js.index("async function editClipboard()")
    marker = """  view.dispatch({ selection: { anchor: view.state.doc.length } });
  await until(() => { view.focus(); return view.hasFocus; });"""
    end = js.index('  report("ready");', start)
    require(js[start:end].count(marker) == 1, "Unknown clipboard focus step")
    js = js[:start] + js[start:end].replace(marker, """  requestFocus();
  await until(() => view.hasFocus);
  view.dispatch({ selection: { anchor: view.state.doc.length } });
  await until(() => {
    const caret = getSelection();
    return view.hasFocus && caret.isCollapsed && caret.anchorNode &&
      view.contentDOM.contains(caret.anchorNode) &&
      view.posAtDOM(caret.anchorNode, caret.anchorOffset) === view.state.doc.length;
  });""") + js[end:]
    fallback = 'run().catch(() => report("failed-probe"));'
    require(js.count(fallback) == 1, "Unknown error callback")
    js = js.replace(fallback, """function requestFocus() {
  window.webkit.messageHandlers.focusEditor.postMessage("focus");
}
run().catch((error) => {
  const kind = String(error?.name || "error").toLowerCase().replace(/[^a-z]/g, "").slice(0, 32);
  const line = Number.isInteger(error?.line) ? error.line : 0;
  report("failed-probe-" + kind + "-" + line + (document.hasFocus() ? "-active" : "-inactive"));
});""")
    if transport:
        require("distinct-formats" in js, "Expected transport fixture")
        js = "globalThis.transportControl = true;\n" + js
    entry = '    case "#resume":'
    require(js.count(entry) == 1, "Unknown scenario dispatch")
    js = js.replace(entry, '    case "#marked": return markedInput();\n' + entry)
    js += "\n" + (ROOT / "marked.js").read_text()
    js = js.replace(entry, '    case "#cancelmarked": return cancelMarkedInput();\n' + entry)
    js = "const appKitHistory = " + json.dumps(appkit) + ";\n" + js
    js += "\n" + (ROOT / "cancel.js").read_text()
    js = js.replace(entry, """    case "#hidden-input-undo": case "#hidden-input-redo":
    case "#hidden-textarea-undo": case "#hidden-textarea-redo":
      window.hiddenHistory = hiddenHistory;
      return requestFocus();
""" + entry)
    js += "\n" + (ROOT / "hidden.js").read_text()
    (dest / "probe.js").write_text(js)
    for name in ("editor.js", "probe.js", "driver.js"):
        print(name, sha256((dest / name).read_bytes()).hexdigest(), flush=True)


def build(root, source, device, identifier, transport=False):
    mobile = device != "macos"
    app = root / "Probe.app"
    resources = app if mobile else app / "Contents/Resources"
    binary = app / "Probe" if mobile else app / "Contents/MacOS/Probe"
    resources.mkdir(parents=True)
    binary.parent.mkdir(exist_ok=True)
    info = dict(CFBundleIdentifier=identifier, CFBundleExecutable="Probe", CFBundleName="Probe",
                CFBundleVersion="1", CFBundleShortVersionString="1.0", CFBundlePackageType="APPL",
                CFBundleInfoDictionaryVersion="6.0")
    if mobile:
        info.update(UIDeviceFamily=[1, 2], MinimumOSVersion="15.0", UILaunchScreen={},
                    LSRequiresIPhoneOS=True, CFBundleSupportedPlatforms=["iPhoneSimulator"])
    else:
        info.update(LSMinimumSystemVersion="12.0")
    ((app if mobile else app / "Contents") / "Info.plist").write_bytes(plistlib.dumps(info))
    assets(source, resources, transport, appkit=not mobile)
    sdk = "iphonesimulator" if mobile else "macosx"
    target = platform.machine() + ("-apple-ios15.0-simulator" if mobile else "-apple-macosx12.0")
    print("Building", device, target, output("xcrun", "--sdk", sdk, "--show-sdk-version"), flush=True)
    subprocess.run(["xcrun", "--sdk", sdk, "swiftc", "-swift-version", "5", "-target", target,
                    "-sdk", output("xcrun", "--sdk", sdk, "--show-sdk-path"),
                    str(ROOT / "main.swift"), "-o", str(binary)], check=True, timeout=240)
    subprocess.run(["codesign", "--force", "--sign", "-", str(app)], check=True, timeout=30)
    subprocess.run(["codesign", "--verify", "--strict", str(app)], check=True, timeout=30)
    return app, binary


def sim(*args, timeout=90):
    return output("xcrun", "simctl", *args, timeout=timeout)


@contextmanager
def installed(device, identifier, app):
    if device == "macos":
        yield None, app.parent
        return
    choices = json.loads(sim("list", "devices", "available", "-j", timeout=300))["devices"]
    version, runtime, model = max(
        ((tuple(map(int, runtime.split("iOS-")[1].split("-"))), runtime, item)
         for runtime, models in choices.items() if ".iOS-" in runtime
         for item in models if item["name"].lower().startswith(device)),
        key=lambda row: row[0])
    print("Simulator", model["name"], version, flush=True)
    # Only install in, terminate apps on and delete our own disposable device.
    udid = sim("create", identifier, model["deviceTypeIdentifier"], runtime)
    require(re.fullmatch("[a-fA-F0-9-]{36}", udid), "Missing new simulator ID")
    try:
        sim("bootstatus", udid, "-b", timeout=900)
        print("Simulator ready", device, flush=True)
        # On a new simulator bootstatus can return well before the first
        # package installation and launch services are responsive. Wait for
        # each original command. Repeating a timed-out launch can replay edits.
        sim("install", udid, str(app), timeout=420)
        print("Simulator installed", device, flush=True)
        data = Path(sim("get_app_container", udid, identifier, "data", timeout=300))
        require(data.is_absolute() and data.is_dir(), "Missing installed app data")
        yield udid, data / "Documents"
    finally:
        subprocess.run(["xcrun", "simctl", "shutdown", udid], timeout=120)
        sim("delete", udid)


@contextmanager
def launch(udid, identifier, binary, mode, nonce, *, first=False):
    if udid:
        message = sim("launch", udid, identifier, mode, nonce, timeout=300 if first else 90)
        match = re.fullmatch(re.escape(identifier) + r": ([1-9][0-9]*)", message)
        require(match, "No simulator process ID")
        try:
            yield int(match[1])
        finally:
            sim("terminate", udid, identifier)
    else:
        with subprocess.Popen([str(binary), mode, nonce]) as child:
            try:
                yield child.pid
            finally:
                child.kill()
                require(child.wait(timeout=10) == -9, "Unexpected macOS process exit")


def verify(data, pid, mode, expected):
    require(data["mode"] == mode and data["pid"] == pid, "Wrong app process or scenario")
    events = data["events"]
    require(isinstance(events, list) and events == expected[:len(events)],
            "Unexpected checkpoints for {}: {}".format(mode, events))
    return events == expected


def run(device, source, merge_stall=False, clipboard=False, transport=False, marked=False):
    identifier = "dev.gitnotes.test.wkview.a" + token_hex(8)
    with TemporaryDirectory() as tmp:
        app, binary = build(Path(tmp), source.resolve(), device, identifier, transport)
        with installed(device, identifier, app) as (udid, directory):
            pids = set()
            plan = clipboard_plan() if clipboard else scenarios(merge_stall)
            if marked:
                expected = TEXT.removesuffix(b"ab") + "中文📝".encode()
                plan = [("marked", ["begin-mark", "replace-mark", "commit-mark", "append-emoji",
                                    "saved-composition"]), ("recover", [receipt(expected)])]
                plan += cancellation_plan(appkit=device == "macos")
                plan += [(f"hidden-{kind}-{action}", ["blocked"])
                         for kind in ("input", "textarea") for action in ("undo", "redo")]
            if transport:
                print("Transport control: composed plain text and separate decomposed marker", flush=True)
                plan = transport_plan()
            for number, (mode, events) in enumerate(plan, 1):
                nonce = token_hex(12)
                path = directory / ("events-" + nonce + ".json")
                require(not path.exists(), "Stale result")
                with launch(udid, identifier, binary, mode, nonce, first=number == 1) as pid:
                    require(pid not in pids, "Expected a fresh app process")
                    pids.add(pid)
                    # A newly booted simulator can start the app well before
                    # its first WebKit process can send a page checkpoint.
                    cold = bool(udid and number == 1)
                    deadline = monotonic() + (300 if cold else 80)
                    data = None
                    while monotonic() < deadline:
                        if path.exists():
                            data = json.loads(path.read_bytes())
                            if mode.startswith("hidden-") and data["events"] == [device, "unavailable"]:
                                events = ["unavailable"]
                            if verify(data, pid, mode, [device] + events):
                                break
                            if cold and len(data["events"]) > 1:
                                cold = False
                                deadline = monotonic() + 80
                        sleep(0.15)
                    else:
                        raise RuntimeError("Timeout at {}: {}".format(mode, data))
                require(verify(json.loads(path.read_bytes()), pid, mode, [device] + events),
                        "Missing final checkpoint")
                print("PASS", device, number, mode, pid, *events, flush=True)
        print("COMPLETE", device, len(pids), flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("device", choices=("macos", "iphone", "ipad"))
    parser.add_argument("assets", type=Path, help="Directory containing the editor fixture and scenario")
    parser.add_argument("--merge-stall", action="store_true", help="Interrupt the second merge save and block reads")
    parser.add_argument("--disposable-clipboard", action="store_true",
                        help="Run only cut/undo/redo/paste and recovery on a disposable host")
    parser.add_argument("--transport-control", action="store_true",
                        help="Require distinct native clipboard representations and reopen the plain text")
    parser.add_argument("--marked", action="store_true", help="Drive native marked text then reopen the draft")
    args = parser.parse_args()
    if args.marked and (args.disposable_clipboard or args.merge_stall):
        parser.error("Run marked input separately")
    if args.transport_control and not args.disposable_clipboard:
        parser.error("The control requires --disposable-clipboard")
    if args.disposable_clipboard and args.merge_stall:
        parser.error("Use a separate profile for clipboard checks")
    run(args.device, args.assets, args.merge_stall, args.disposable_clipboard, args.transport_control, args.marked)
