"""Check the Windows WebView2 editor with the same restart sequence as WKWebView."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from run import ROOT, require, scenarios, verify


def prepare(folder, source):
    dest = folder / "assets"
    dest.mkdir()
    for name in ("editor.js", "probe.js", "licenses.md", "index.html"):
        shutil.copyfile(source / name, dest / name)
    driver = (ROOT / "driver.js").read_text()
    endpoint = "window.webkit.messageHandlers.checkpoint"
    require(driver.count(endpoint) == 1, "Unknown event bridge")
    (folder / "driver.js").write_text(driver.replace(endpoint, "window.chrome.webview"))
    for path in (dest / "editor.js", dest / "probe.js", folder / "driver.js"):
        print(path.name, sha256(path.read_bytes()).hexdigest(), flush=True)


def run(source, merge_stall=False):
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        prepare(folder, source)
        project = folder / "windows"
        project.mkdir()
        for name in ("Probe.csproj", "Program.cs"):
            shutil.copyfile(ROOT / "windows" / name, project / name)
        subprocess.run(["dotnet", "build", "-warnaserror:MSB3277", "-c", "Release", "-o", str(folder / "bin")],
                       cwd=project, check=True, timeout=240)
        binary = folder / "bin/Probe.exe"
        pids = set()
        versions = set()
        for number, (mode, events) in enumerate(scenarios(merge_stall), 1):
            report = folder / f"events-{number}.json"
            expected = ["windows", *events]
            with subprocess.Popen([binary, folder, mode, report]) as process:
                try:
                    pid = process.pid
                    require(pid not in pids, "Expected a new editor process")
                    pids.add(pid)
                    deadline = monotonic() + 60
                    data = None
                    while monotonic() < deadline:
                        require(process.poll() is None, "Unexpected WebView2 app exit")
                        if report.exists():
                            data = json.loads(report.read_bytes())
                            if verify(data, pid, mode, expected):
                                break
                        sleep(0.15)
                    else:
                        raise RuntimeError("Timeout at {}: {}".format(mode, data))
                finally:
                    process.kill()
                    process.wait(timeout=15)
            require(verify(json.loads(report.read_bytes()), pid, mode, expected), "Missing final event")
            version = Path(str(report) + ".version").read_text()
            require(re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", version), "Invalid WebView2 version")
            versions.add(version)
            print("PASS", "windows", number, mode, pid, *events, flush=True)
        require(len(versions) == 1, "WebView2 changed during the run")
        print("WebView2 version", versions.pop())
        # Wait for the last browser process to release its profile.
        for _ in range(60):
            try:
                shutil.rmtree(folder / "profile")
                break
            except PermissionError:
                sleep(0.5)
    print("COMPLETE", "windows", len(pids))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path)
    parser.add_argument("--merge-stall", action="store_true", help="Interrupt the second merge save and block reads")
    args = parser.parse_args()
    run(args.assets.resolve(), args.merge_stall)
