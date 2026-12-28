"""Use the system file chooser database without setting a default handler."""
import json
from pathlib import Path
import plistlib
from subprocess import run, check_output
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

register = "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"


def command(*args):
    run(args, timeout=90, check=True)


def test(work):
    print("Location", work.parent.name == "Applications", "normal foreground app", flush=True)
    query = work / "inspect"
    command("xcrun", "swiftc", "probe.swift", "-o", query)
    app = work / "Markdown Test.app"
    notes = [work / ("日記 A & B (一) % # 😀." + ext) for ext in ("md", "markdown")]
    content = "# 海風\r\n😀  \r\n".encode("utf-8-sig")
    for note in notes:
        note.write_bytes(content)

    def observe():
        return [json.loads(check_output([query, "inspect", note, app], timeout=15)) for note in notes]

    before = observe()
    assert not any(item["listed"] for item in before)
    info = plistlib.loads(Path("association.plist").read_bytes())
    info.update(CFBundlePackageType="APPL", CFBundleName="Markdown Test", CFBundleExecutable="probe",
                CFBundleIdentifier="org.example.check.p" + uuid4().hex, CFBundleVersion="1",
                NSPrincipalClass="NSApplication", LSMinimumSystemVersion="12.3")
    directory = app / "Contents/MacOS"
    directory.mkdir(parents=True)
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
    binary = directory / "probe"
    binary.write_bytes(query.read_bytes())
    binary.chmod(0o755)
    command("codesign", "--force", "--sign", "-", app)
    command("codesign", "--verify", "--strict", app)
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
            assert len(result["urls"]) == 1
            received = Path(result["urls"][0])
            assert received.is_absolute() and received.samefile(note) and received.name == note.name
            if i == 1:
                pid = result["pid"]
            assert pid == result["pid"]
            assert all(n.read_bytes() == content for n in notes)
            print("PASS", note.suffix, "cold" if i == 1 else "warm same process", "identity, name and bytes", flush=True)
        assert all(item["listed"] and item["type"] == "net.daringfireball.markdown" and item["plain"]
                   for item in current)
        assert all(not original["default"] or original["default"] == item["default"]
                   for original, item in zip(before, current))
    finally:
        command(register, "-u", app)


if __name__ == "__main__":
    applications = Path.home() / "Applications"
    applications.mkdir(exist_ok=True)
    # Inspect the temporary copy first, then the user Applications location.
    try:
        with TemporaryDirectory(prefix="Open 中文 ") as root:
            test(Path(root).resolve())
    except AssertionError:
        print("Temporary location verification failed, comparing the installed location", flush=True)
    with TemporaryDirectory(prefix="Open 中文 ", dir=applications) as root:
        test(Path(root).resolve())
