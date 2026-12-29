from pathlib import Path
from uuid import uuid4
import os, platform, plistlib, shutil, subprocess

app = Path("build/Probe.app").absolute()
contents = app / "Contents"
exe = contents / "MacOS/Probe"
exe.parent.mkdir(parents=True)
shutil.copytree("bridge/assets", contents / "Resources")
info = dict(CFBundleIdentifier="org.example.roundtrip" + uuid4().hex,
            CFBundleExecutable="Probe", CFBundleName="Probe", CFBundlePackageType="APPL",
            CFBundleVersion="1", CFBundleShortVersionString="1.0", LSMinimumSystemVersion="12.0")
(contents / "Info.plist").write_bytes(plistlib.dumps(info))
subprocess.run(["xcrun", "--sdk", "macosx", "swiftc", "-swift-version", "5",
                "-target", platform.machine() + "-apple-macosx12.0",
                "bridge/main.swift", "-o", exe], check=True)
subprocess.run(["codesign", "--force", "--sign", "-", app], check=True)
subprocess.run(["codesign", "--verify", "--strict", app], check=True)
os.environ["PROBE"] = str(exe)
subprocess.run(["cargo", "test", "--locked", "--lib", "bridge::editor_to_native_recovery",
                "--", "--ignored", "--exact", "--nocapture"], check=True)
