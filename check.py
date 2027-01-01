"""Only exercise the two generated packages on a disposable Windows runner."""
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import subprocess
from tempfile import TemporaryDirectory


def silent(exe, arg, folder):
    command = subprocess.list2cmdline([str(exe), "/S"]) + " " + arg + str(folder)
    subprocess.run(command, timeout=100, check=True)


def test(folder):
    app = folder / "storage-exercise.exe"
    receipt = app.with_suffix(".json")
    first = "\ufeff試寫\r\n春🌱  \r\n"
    second = first + "秋🌱  \r\n"
    origins = set()

    def exercise(label, phase, before, after):
        print("launch", label, phase, flush=True)
        assert not receipt.exists()
        with subprocess.Popen([app], env={**os.environ, "EXERCISE_PHASE": phase},
                              creationflags=subprocess.CREATE_NO_WINDOW) as process:
            try:
                # Use only the launched process and its synthetic completion title.
                wait = f"""
                $p = Get-Process -Id {process.pid} -ErrorAction Stop
                $end = [DateTime]::UtcNow.AddSeconds(45)
                do {{
                    $p.Refresh()
                    if ($p.HasExited) {{ throw 'Unexpected exit' }}
                    if ($p.MainWindowTitle -eq 'Storage complete') {{
                        if (!$p.CloseMainWindow()) {{ throw 'Cannot close window' }}
                        exit 0
                    }}
                    Start-Sleep -Milliseconds 100
                }} while ([DateTime]::UtcNow -lt $end)
                throw 'No WebView2 completion signal'
                """
                subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", wait],
                               check=True, timeout=60)
                assert process.wait(timeout=20) == 0
            finally:
                if process.poll() is None:
                    process.kill()
        result = json.loads(receipt.read_text(encoding="utf-8"))
        receipt.unlink()
        assert len(result) == 6, result
        build, action, origin, engine, prior, current = result
        assert (label, phase) == (build, action), result
        assert (prior, current) == (before, after), result
        assert origin in ("http://tauri.localhost", "https://tauri.localhost"), origin
        assert "Edg/" in engine, engine
        origins.add(origin)
        assert len(origins) == 1
        print("PASS", build, phase, origin, engine.split("Edg/")[-1], len(current.encode()),
              sha256(current.encode()).hexdigest(), flush=True)

    try:
        silent(Path("FIRST.exe").resolve(), "/D=", folder)
        assert app.is_file()
        previous = sha256(app.read_bytes()).digest()
        exercise("FIRST", "write", None, first)
        exercise("FIRST", "read", first, first)
        silent(Path("SECOND.exe").resolve(), "/D=", folder)
        assert sha256(app.read_bytes()).digest() != previous
        exercise("SECOND", "read", first, first)
        exercise("SECOND", "append", first, second)
        exercise("SECOND", "read", second, second)
    finally:
        uninstaller = folder / "uninstall.exe"
        if uninstaller.is_file():
            silent(uninstaller, "_?=", folder)
    assert not app.exists()
    print("PASS removed synthetic app after in-place upgrade", flush=True)


if __name__ == "__main__":
    if not __debug__ or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        raise SystemExit("Requires a disposable hosted machine")
    print("Windows", platform.version(), flush=True)
    with TemporaryDirectory() as tmp:
        test(Path(tmp).resolve() / "中文 App")
