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
        ("clipboard", ["ready", "selected", "saved-1", "cut", "undone", "redone", "pasted"]),
        ("recover", [receipt(text)]),
    ]


def scenarios(merge_stall):
    return [("merge-stall", STALL) if merge_stall and mode == "merge" else (mode, events)
            for mode, events in PLAN]


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def output(*args, timeout=90):
    return subprocess.check_output(args, timeout=timeout, text=True).strip()


def assets(source, dest):
    for name in ("index.html", "editor.js", "licenses.md"):
        shutil.copyfile(source / name, dest / name)
    shutil.copyfile(ROOT / "driver.js", dest / "driver.js")
    # Adapt only the scenario script. Keep the app module intact.
    js = (source / "probe.js").read_text()
    start = js.index("async function receipt(source) {")
    end = js.index("\n}", start)
    require("crypto.subtle.digest" in js[start:end] and "report(" in js[start:end], "Unknown receipt")
    js = js[:start] + """async function receipt(source) {
  window.webkit.messageHandlers.digest.postMessage(source);""" + js[end:]
    # WKWebView's custom scheme needs native hashing for the record list too.
    start = js.index('  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(JSON.stringify(manifest)))')
    end = js.index('  if (!first) {', start)
    js = js[:start] + '  window.webkit.messageHandlers.manifest.postMessage(JSON.stringify(manifest));\n' + js[end:]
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
    (dest / "probe.js").write_text(js)
    for name in ("editor.js", "probe.js", "driver.js"):
        print(name, sha256((dest / name).read_bytes()).hexdigest(), flush=True)


def build(root, source, device, identifier):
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
    assets(source, resources)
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
    choices = json.loads(sim("list", "devices", "available", "-j"))["devices"]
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
        sim("install", udid, str(app), timeout=180)
        data = Path(sim("get_app_container", udid, identifier, "data"))
        require(data.is_absolute() and data.is_dir(), "Missing installed app data")
        yield udid, data / "Documents"
    finally:
        subprocess.run(["xcrun", "simctl", "shutdown", udid], timeout=120)
        sim("delete", udid)


@contextmanager
def launch(udid, identifier, binary, mode, nonce):
    if udid:
        message = sim("launch", udid, identifier, mode, nonce)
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



def size_plan():
    body = "\ufeff# 版本 🌱  \r\n\r\n第二行 e\u0301  ".encode()
    return [
        ("size", ["incorrect-size", "new-snapshot", "hint-present", "both-refused", "manifest", receipt(body)]),
        ("size", ["hint", "manifest", "intact-after-restart", "active-retained", "fresh-delete", receipt(body)]),
    ]


def verify(data, pid, mode, expected, manifests):

    require(data["mode"] == mode and data["pid"] == pid, "Wrong app process or scenario")
    events = data["events"]
    require(isinstance(events, list) and len(events) <= len(expected), "Extra checkpoints")
    if mode == "size":
        for i, event in enumerate(events):
            if expected[i] == "hint" and event in ("hint-present", "hint-missing"):
                expected[i] = event
            if expected[i] == "manifest" and re.fullmatch("manifest-[0-9a-f]{64}", event):
                manifests.add(event)
                require(len(manifests) == 1, "Record IDs or metadata changed on restart")
                expected[i] = event
    require(isinstance(events, list) and events == expected[:len(events)],
            "Unexpected checkpoints for {}: {}".format(mode, events))
    return events == expected


def run(device, source, merge_stall=False):
    identifier = "dev.gitnotes.test.wkview.a" + token_hex(8)
    with TemporaryDirectory() as tmp:
        app, binary = build(Path(tmp), source.resolve(), device, identifier)
        with installed(device, identifier, app) as (udid, directory):
            pids = set()
            manifests = set()
            for number, (mode, events) in enumerate(size_plan(), 1):
                nonce = token_hex(12)
                path = directory / ("events-" + nonce + ".json")
                require(not path.exists(), "Stale result")
                with launch(udid, identifier, binary, mode, nonce) as pid:
                    require(pid not in pids, "Expected a fresh app process")
                    pids.add(pid)
                    deadline = monotonic() + 80
                    data = None
                    while monotonic() < deadline:
                        if path.exists():
                            data = json.loads(path.read_bytes())
                            if verify(data, pid, mode, [device] + events, manifests):
                                break
                        sleep(0.15)
                    else:
                        raise RuntimeError("Timeout at {}: {}".format(mode, data))
                require(verify(json.loads(path.read_bytes()), pid, mode, [device] + events, manifests),
                        "Missing final checkpoint")
                print("PASS", device, number, mode, pid, *data["events"], flush=True)
        print("COMPLETE", device, len(pids), flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("device", choices=("macos", "iphone", "ipad"))
    parser.add_argument("assets", type=Path, help="Directory containing the editor fixture and scenario")
    parser.add_argument("--merge-stall", action="store_true", help="Interrupt the second merge save and block reads")
    args = parser.parse_args()
    run(args.device, args.assets, args.merge_stall)
