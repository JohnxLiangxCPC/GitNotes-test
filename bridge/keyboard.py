"""Build an isolated WKWebView editor app and check storage across host-driven stops."""
import sys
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
def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def output(*args, timeout=90):
    return subprocess.check_output(args, timeout=timeout, text=True).strip()


def sim(*args, timeout=90):
    return output("xcrun", "simctl", *args, timeout=timeout)


@contextmanager
def installed(device, identifier, app):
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
        sim("install", udid, str(app), timeout=360)
        data = Path(sim("get_app_container", udid, identifier, "data"))
        require(data.is_absolute() and data.is_dir(), "Missing installed app data")
        yield udid, data / "Documents"
    finally:
        subprocess.run(["xcrun", "simctl", "shutdown", udid], timeout=120)
        sim("delete", udid)


@contextmanager
def launch(udid, identifier, binary, mode, nonce):
    if udid:
        message = sim("launch", udid, identifier, mode, nonce, timeout=180)
        match = re.fullmatch(re.escape(identifier) + r": ([1-9][0-9]*)", message)
        require(match, "No simulator process ID")
        try:
            yield int(match[1])
        finally:
            sim("terminate", udid, identifier)


def build():
    arch = platform.machine()
    app = Path("build/Probe.app").absolute()
    shutil.copytree(ROOT / "assets", app)
    p = app / "editor.js"
    assert sha256(p.read_bytes()).hexdigest() == 'b32134c4c68d1a07f877a9edbca5daee0c42829eec9e1ce896b58e796951b347'
    s = p.read_text()
    helper = Path('bridge/editorCaret.ts').read_text()
    lines = helper.splitlines()
    assert lines[0] == 'import type { EditorView } from "@codemirror/view";'
    js = '\n'.join(lines[1:]).replace('view: EditorView', 'view')
    marker = '\t\t\tDy,\n\t\t\tI.updateListener'
    assert s.count(marker) == 1
    p.write_text(s.replace(marker, '\t\t\tWr.define(observeCaret),\n' + marker) + '\n' + js + '\n')
    script = app / "probe.js"
    body = script.read_text().replace("console.log(", "send(")
    assert body.count("height:innerHeight,") == 1
    body = body.replace("height:innerHeight,", "height:innerHeight, visualHeight:viewPort.height,")
    script.write_text("""function sizePage() {
  if (visualViewport.scale !== 1) return;
  document.body.style.height = visualViewport.height + "px";
  document.body.style.position = "absolute";
  document.body.style.width = "100%";
  document.body.style.top = visualViewport.offsetTop + "px";
}
visualViewport.addEventListener("resize", sizePage);
visualViewport.addEventListener("scroll", sizePage);
sizePage();
const send = text => window.webkit.messageHandlers.checkpoint.postMessage(text);
window.addEventListener("error", () => send("js error"));
""" + body)
    print("Editor SHA",sha256((app / "editor.js").read_bytes()).hexdigest())
    identifier = "org.example.probe" + token_hex(12)
    info = dict(CFBundleIdentifier=identifier, CFBundleExecutable="Probe", CFBundleName="Probe",
                CFBundleVersion="1", CFBundleShortVersionString="1.0", CFBundlePackageType="APPL",
                CFBundleInfoDictionaryVersion="6.0", UIDeviceFamily=[1, 2], MinimumOSVersion="15.4",
                UILaunchScreen={}, LSRequiresIPhoneOS=True, CFBundleSupportedPlatforms=["iPhoneSimulator"])
    (app / "Info.plist").write_bytes(plistlib.dumps(info))
    sdk = output("xcrun", "--sdk", "iphonesimulator", "--show-sdk-path")
    subprocess.run(["xcrun", "--sdk", "iphonesimulator", "swiftc", "-swift-version", "5",
                    "-target", arch + "-apple-ios15.4-simulator", "-sdk", sdk,
                    ROOT / "keyboard.swift",
                    "-o", app / "Probe"], check=True)
    subprocess.run(["codesign", "--force", "--sign", "-", app], check=True)
    subprocess.run(["codesign", "--verify", "--strict", app], check=True)
    print(output("xcrun", "vtool", "-show-build", app / "Probe"), flush=True)
    return identifier, app


identifier, app = build()
device = sys.argv[1]
require(device in ("iphone", "ipad"), "Unknown target")
pids = set()
with installed(device, identifier, app) as (udid, folder):
    for mode in ("edit", "reopen"):
        with launch(udid, identifier, None, mode, "probe") as pid:
            require(pid not in pids, "Reused PID")
            pids.add(pid)
            def receipt(name):
                end = monotonic() + 90
                while not (folder / name).exists():
                    if (folder / "failure").exists():
                        raise RuntimeError((folder / "failure").read_text()[:120])
                    if monotonic() >= end:
                        marks = ("beforeSwitch", "background", "active", "edit", "reopen")
                        received = [mark for mark in marks if (folder / mark).exists()]
                        raise RuntimeError(f"{name} timed out after {received}")
                    sleep(.2)
                require(int((folder / name).read_text()) == pid, "Wrong PID at " + name)
                print("Received", device, name, pid, flush=True)

            if mode == "edit":
                receipt("beforeSwitch")
                sim("launch", udid, "com.apple.Preferences", timeout=180)
                receipt("background")
                require(not (folder / "edit").exists(), "Finished before return")
                # Do not replay the edit arguments. A cold start has no valid mode.
                # The native didBecomeActive receipt must come from the original PID.
                reply = sim("launch", udid, identifier, timeout=180)
                print("Activation", device, reply.replace(identifier, "probe")[:120], flush=True)
                reported = re.fullmatch(re.escape(identifier) + r": ([1-9][0-9]*)", reply)
                if reported:
                    require(int(reported[1]) == pid, "App restarted on resume")
                receipt("active")
                print("Background and return", device, pid, flush=True)
            receipt(mode)
            if mode == "edit":
                measurements = [json.loads(p.read_bytes()) for p in sorted(folder.glob("step*"))]
                for item in measurements:
                    print("Measured", item, flush=True)
            if (folder / "failure").exists():
                raise RuntimeError((folder / "failure").read_text()[:120])
            if mode == "edit":
                require([m["step"] for m in measurements] == [1, 2, 3, 4, 5], "Missing steps")
                for item in measurements:
                    require(item["device"] == device and item["pid"] == pid and
                            item["visible"] and item["correct"], "Mismatch")
                require(not measurements[0]["keyboard"], "Keyboard visible from start")
                for item in measurements[1:]:
                    require(item["keyboard"] >= 130 and item["focus"] and
                            measurements[0]["visualHeight"] - item["visualHeight"] >= 110, "No shrink")
        print("PASS", device, mode, pid, flush=True)
