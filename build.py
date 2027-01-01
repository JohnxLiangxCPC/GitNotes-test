"""Build two standalone, same-version synthetic WebView2 clients on a fresh runner."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import sys
import shutil
import struct
import subprocess
import zlib


def chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))


def icon():
    header = struct.pack(">IIBBBBB", 256, 256, 8, 6, 0, 0, 0)
    image = zlib.compress((b"\x00" + b"\x16\x42\x58\xff" * 256) * 256)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", image) + chunk(b"IEND", b"")
    icons = Path("src-tauri/icons")
    icons.mkdir()
    (icons / "icon.png").write_bytes(png)
    (icons / "icon.ico").write_bytes(struct.pack("<HHHBBBBHHII",0,1,1,0,0,0,0,1,32,len(png),22) + png)


if __name__ == "__main__":
    if sys.argv[1:] == ["--local"]:
        cli = ["tauri"]
    elif not sys.argv[1:] and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted":
        cli = ["npx.cmd", "--yes", "--package", "@tauri-apps/cli@2.13.1", "tauri"]
    else:
        raise SystemExit("Use --local with a local Tauri CLI to compile only")
    icon()
    config = dict(productName="StorageExercise", identifier="org.example.storage-exercise", version="0.1.0",
                  build={"frontendDist": "../www"}, app={"withGlobalTauri": True, "windows": [{"title":"Storage"}]},
                  bundle={"icon":["icons/icon.ico"], "windows":{"nsis":{"installMode":"currentUser"}}})
    Path("src-tauri/tauri.conf.json").write_text(json.dumps(config))
    with TemporaryDirectory(dir=os.environ.get("RUNNER_TEMP")) as temp:
        root = Path(temp).resolve()
        (root / "ui").mkdir()
        relative = Path(os.path.relpath(root / "ui", "src-tauri")).as_posix()
        overlay = {"build": {"frontendDist": relative},
                   "app": {"security": {"capabilities": [{
                       "identifier": "status", "webviews": ["main"],
                       "permissions": ["core:window:allow-set-title"]
                   }]}}}
        options = root / "stage.json"
        options.write_text(json.dumps(overlay), encoding="utf-8")
        for label in ("FIRST", "SECOND"):
            page = Path("fixture.html").read_text(encoding="utf-8").replace("FIRST", label)
            (root / "ui/index.html").write_text(page, encoding="utf-8")
            (root / "ui/signal.js").write_text(
                'window.ready = () => window.__TAURI_INTERNALS__.invoke("plugin:window|set_title",'
                '{label:"main",value:"Storage complete"});')
            Path("src-tauri/build.rs").write_text("fn main() { tauri_build::build() } // " + label)
            subprocess.run([*cli, "build", "--debug", "--no-bundle", "--config", options], check=True)
            debug = Path("src-tauri/target/debug")
            if b"/signal.js" not in (debug / "storage-exercise.exe").read_bytes():
                raise RuntimeError("Missing staged script")
            subprocess.run([*cli, "bundle", "--debug", "--bundles", "nsis", "--ci"], check=True)
            setup, = (debug / "bundle/nsis").glob("*-setup.exe")
            shutil.copyfile(setup, label + ".exe")
    assert Path("FIRST.exe").read_bytes() != Path("SECOND.exe").read_bytes()
