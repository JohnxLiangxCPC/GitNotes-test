"""Use the system file chooser database without setting a default handler."""
import json
from hashlib import sha256
import os
import platform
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
    folder = work / "notes"
    folder.mkdir()
    notes = [folder / ("日記 A & B (一) % # 😀." + ext) for ext in ("md", "markdown")]
    if reverse:
        notes.reverse()
    contents = {
        ".md": "# 海風\r\n😀  \r\n".encode("utf-8-sig"),
        ".markdown": "# 星光\n\ne\u0301 ✨\t  ".encode("utf-8"),
    }
    for note in notes:
        note.write_bytes(contents[note.suffix])

    def git(*args):
        return check_output(["git", "-C", folder, *args], timeout=20)

    git("init", "-q")
    git("add", "--", *[note.name for note in notes])
    git("-c", "user.name=Example", "-c", "user.email=test@example.org", "commit", "-qm", "Initial")
    base = git("rev-parse", "HEAD").decode().strip()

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
    assert check_output(["xcrun", "lipo", "-archs", binary], text=True).strip() == platform.machine()
    dependencies = check_output(["xcrun", "otool", "-L", binary], text=True).splitlines()[1:]
    assert dependencies
    for line in dependencies:
        assert line.strip().startswith(("/System/Library/", "/usr/lib/")), line
    print("PASS system libraries only", len(dependencies), flush=True)
    for copy in (bundle, packaged, app):
        command("codesign", "--verify", "--strict", "--all-architectures", copy)
    print("PASS native, staged, mounted and installed signatures, no re-sign", flush=True)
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
        prior_pid = None
        for launch in range(2):
            for i, note in enumerate(notes, 1):
                receipt = work / f"receipt-{i}.json"
                assert not receipt.exists()
                command("/usr/bin/open", "-a", app, note)
                for _ in range(150):
                    if receipt.exists():
                        break
                    time.sleep(0.2)
                result = json.loads(receipt.read_bytes())
                receipt.unlink()
                assert result["text"].encode() == contents[note.suffix]
                assert len(result["urls"]) == 1
                received = Path(result["urls"][0])
                assert received.is_absolute() and received.samefile(note) and received.name == note.name
                if i == 1:
                    pid = result["pid"]
                    assert pid != prior_pid
                else:
                    assert result["channel"] and result["after_ready"]
                assert pid == result["pid"]
                if i == 2 and launch == 0:
                    previous = contents[note.suffix]
                    contents[note.suffix] = previous.decode().replace("海風", "晴天").replace("星光", "晴天").encode()
                    assert previous != contents[note.suffix] and len(previous) == len(contents[note.suffix])
                    tip = result["tip"]
                    assert git("rev-list", "--parents", "-1", "HEAD").decode().split() == [tip, base]
                assert result["tip"] == (base if not launch and i == 1 else tip)
                assert git("rev-parse", "HEAD").decode().strip() == result["tip"]
                assert bytes(result["sha256"]) == sha256(contents[note.suffix]).digest()
                for n in notes:
                    assert git("show", "HEAD:" + n.name) == n.read_bytes() == contents[n.suffix]
                assert not git("status", "--porcelain", "-uno")
                print("PASS", launch + 1, note.suffix, "cold" if i == 1 else "warm",
                      result["tip"], result["ssl"], len(contents[note.suffix]), flush=True)
            for _ in range(100):
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    break
                time.sleep(0.1)
            else:
                raise RuntimeError("Application did not exit")
            prior_pid = pid
        git("fsck", "--full", "--no-progress")
        print("PASS one edit, one commit, same history and bytes on relaunch", flush=True)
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
