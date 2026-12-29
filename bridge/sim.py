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
def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def output(*args, timeout=90):
    return subprocess.check_output(args, timeout=timeout, text=True).strip()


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
    target = {"arm64": "aarch64-apple-ios-sim", "x86_64": "x86_64-apple-ios"}[arch]
    subprocess.run(["rustup", "target", "add", target], check=True)
    subprocess.run(["cargo", "build", "--lib", "--locked", "--release", "--target", target], check=True)
    lib = Path("target", target, "release", "libgitnotes_filesystem_tests.a")
    app = Path("build/Probe.app").absolute()
    shutil.copytree(ROOT / "assets", app)
    identifier = "org.example.probe" + token_hex(12)
    info = dict(CFBundleIdentifier=identifier, CFBundleExecutable="Probe", CFBundleName="Probe",
                CFBundleVersion="1", CFBundleShortVersionString="1.0", CFBundlePackageType="APPL",
                CFBundleInfoDictionaryVersion="6.0", UIDeviceFamily=[1, 2], MinimumOSVersion="15.4",
                UILaunchScreen={}, LSRequiresIPhoneOS=True, CFBundleSupportedPlatforms=["iPhoneSimulator"])
    (app / "Info.plist").write_bytes(plistlib.dumps(info))
    sdk = output("xcrun", "--sdk", "iphonesimulator", "--show-sdk-path")
    subprocess.run(["xcrun", "--sdk", "iphonesimulator", "swiftc", "-swift-version", "5",
                    "-target", arch + "-apple-ios15.4-simulator", "-sdk", sdk,
                    "-import-objc-header", ROOT / "mobile.h", ROOT / "main.swift", lib,
                    "-o", app / "Probe"], check=True)
    subprocess.run(["codesign", "--force", "--sign", "-", app], check=True)
    subprocess.run(["codesign", "--verify", "--strict", app], check=True)
    print(output("xcrun", "vtool", "-show-build", app / "Probe"), flush=True)
    return identifier, app


def verify(folder, mode):
    require(not (folder / "failure").exists(), "probe failed")
    require(not (folder / "input").exists() and not (folder / "reply").exists(), "stale exchange")
    root = folder / "工作區 🌱"
    original = "\ufeff# 筆記 🌱  \r\n\r\n原文\r\n\r\n{{未知}} e\u0301\t  "
    expected = {"保留.md": "旁邊的筆記",
                "離線 空格 #%.md": original.replace("原文", "新版" if mode == "save" else "外部")}
    if mode == "rescue":
        expected["救援副本.md"] = original.replace("原文", "草稿")
    require(set(f.name for f in root.iterdir()) == set(expected), "unexpected file")
    for name, text in expected.items():
        body = (root / name).read_bytes()
        require(body == text.encode(), "mismatched bytes")
        print(name, len(body), sha256(body).hexdigest()[:12], flush=True)


identifier, app = build()
for device in ("iphone", "ipad"):
    pids = set()
    with installed(device, identifier, app) as (udid, folder):
        for mode in ("save", "draft", "rescue"):
            with launch(udid, identifier, None, mode, "probe") as pid:
                require(pid not in pids, "PID reused")
                pids.add(pid)
                end = monotonic() + 90
                while not (folder / mode).exists():
                    if (folder / "failure").exists():
                        raise RuntimeError((folder / "failure").read_text()[:100])
                    require(monotonic() < end, mode + " timed out")
                    sleep(.2)
                data = json.loads((folder / mode).read_bytes())
                print(data, flush=True)
                require(data["mode"] == mode and data["device"] == device and int(data["pid"]) == pid,
                        "unexpected device or process")
                verify(folder, mode)
            verify(folder, mode)
            print("PASS", device, mode, "before and after termination", flush=True)
