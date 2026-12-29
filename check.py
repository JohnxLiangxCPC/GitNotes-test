"""Use the system file chooser database without setting a default handler."""
import json
from pathlib import Path
import plistlib
from subprocess import run, check_output
from tempfile import TemporaryDirectory
import time

register = "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"


def command(*args):
    run(args, timeout=90, check=True)


def test(work, packaged, *, reverse=False):
    print("Location", work.parent.name == "Applications", "normal foreground app", flush=True)
    query = work / "inspect"
    command("xcrun", "swiftc", "probe.swift", "-o", query)
    app = work / "Markdown Probe.app"
    notes = [work / ("日記 A & B (一) % # 😀." + ext) for ext in ("md", "markdown")]
    if reverse:
        notes.reverse()
    contents = {
        ".md": "# 海風\r\n😀  \r\n".encode("utf-8-sig"),
        ".markdown": "# 星光\n\ne\u0301 ✨\t  ".encode("utf-8"),
    }
    for note in notes:
        note.write_bytes(contents[note.suffix])

    def observe():
        return [json.loads(check_output([query, "inspect", note, app], timeout=15)) for note in notes]

    before = observe()
    assert not any(item["listed"] for item in before)
    command("ditto", packaged, app)
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    declarations = plistlib.loads(Path("association.plist").read_bytes())["CFBundleDocumentTypes"]
    assert info["LSMinimumSystemVersion"] == "12.3"
    assert len(info["CFBundleDocumentTypes"]) == 1
    actual = info["CFBundleDocumentTypes"][0]
    for key, value in declarations[0].items():
        assert actual[key] == value, (key, actual[key], value)
    print("PASS installed association", actual, flush=True)
    binary = app / "Contents/MacOS" / info["CFBundleExecutable"]
    bundle = Path("src-tauri/target/release/bundle/reference.app")
    assert binary.read_bytes() == (bundle / binary.relative_to(app)).read_bytes()
    assert (app / "Contents/Info.plist").read_bytes() == (bundle / "Contents/Info.plist").read_bytes()
    assert check_output(["xcrun", "lipo", "-archs", binary], text=True).strip() == "arm64"
    for copy in (bundle, packaged, app):
        command("codesign", "--verify", "--strict", "--all-architectures", copy)
    print("PASS native arm64, staged, mounted and installed signatures, no re-sign", flush=True)
    command(register, "-f", app)
    try:
        for attempt in range(10):
            current = observe()
            if all(item["listed"] for item in current):
                break
            time.sleep(0.4)
        for original, item, note in zip(before, current, notes):
            print(note.suffix, "prior", original["type"], "current", item["type"], "plain", item["plain"],
                  "listed", item["listed"], "default preserved", item["default"] == original["default"], flush=True)
        for i, note in enumerate(notes, 1):
            command("/usr/bin/open", "-a", app, note)
            receipt = work / f"receipt-{i}.json"
            for _ in range(100):
                if receipt.exists():
                    break
                time.sleep(0.2)
            result = json.loads(receipt.read_text())
            assert result["text"].encode() == contents[note.suffix]
            print("Tauri event after Ready", result["after_ready"], "IPC channel", result["channel"], flush=True)
            if i == 2:
                assert result["channel"] and result["after_ready"]
            assert len(result["urls"]) == 1
            received = Path(result["urls"][0])
            assert received.is_absolute() and received.samefile(note) and received.name == note.name
            if i == 1:
                pid = result["pid"]
            assert pid == result["pid"]
            assert all(n.read_bytes() == contents[n.suffix] for n in notes)
            print("PASS", note.suffix, "cold" if i == 1 else "warm same process", "identity, name and bytes", flush=True)
        assert all(item["listed"] and item["type"] == "net.daringfireball.markdown" and item["plain"]
                   for item in current)
        assert all(original["default"] == item["default"]
                   for original, item in zip(before, current))
    finally:
        command(register, "-u", app)


if __name__ == "__main__":
    applications = Path.home() / "Applications"
    applications.mkdir(exist_ok=True)
    image, = Path("src-tauri/target/release/bundle/dmg").glob("*.dmg")
    command("hdiutil", "verify", image)
    with TemporaryDirectory() as folder:
        mount = Path(folder) / "mount"
        command("hdiutil", "attach", "-readonly", "-nobrowse", "-noautoopen", "-mountpoint", mount, image)
        try:
            assert mount.is_mount()
            assert (mount / "Applications").readlink() == Path("/Applications")
            packaged, = mount.glob("*.app")
            for reverse in (False, True):
                with TemporaryDirectory(prefix="Open 中文 ", dir=applications) as root:
                    test(Path(root).resolve(), packaged, reverse=reverse)
        finally:
            for delay in (0, 2, 5, 10, 20):
                time.sleep(delay)
                if not run(["hdiutil", "detach", mount], timeout=90).returncode:
                    print("PASS detached image")
                    break
            else:
                raise RuntimeError("Could not unmount test volume")
