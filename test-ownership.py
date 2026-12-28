"""Run only in the disposable Windows GitHub Actions account."""
from contextlib import ExitStack
from hashlib import sha256
import os
from pathlib import Path
import platform
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4
import winreg

shell = runpy.run_path(str(Path(__file__).with_name("shell-probe.py")))
exts = (".md", ".markdown")
progid = "GitNotes.Markdown"
classes = "Software\\Classes\\"
choice = r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts"


def read(key, name=""):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            return winreg.QueryValueEx(k, name)[0]
    except FileNotFoundError:
        return None


def registered(folder):
    exe = folder / "gitnotes.exe" if folder else None
    for ext in exts:
        assert read(classes + ext + r"\OpenWithProgids", progid) == ("" if exe else None)
    for suffix, expected in (("", "Git Notes Markdown"), (r"\DefaultIcon", f'"{exe}",0'),
                             (r"\shell\open\command", f'"{exe}" "%1"')):
        assert read(classes + progid + suffix) == (expected if exe else None), suffix


def build(work):
    for file in ("associations.nsh", "association-test.nsi"):
        shutil.copyfile(Path(__file__).with_name(file), work / file)
    print("NSIS hook SHA-256", sha256((work / "associations.nsh").read_bytes()).hexdigest(), flush=True)
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    source = work / "receipt.cs"
    source.write_text(shell["STUB"], encoding="ascii")
    for version in ("first", "second"):
        subprocess.run([compiler, "/nologo", "/target:winexe", "/out:receipt-" + version + ".exe", source.name],
                       cwd=work, check=True)
        subprocess.run([sys.argv[1], "/V2", "/DBUILD=" + version, "association-test.nsi"], cwd=work, check=True)
    assert (work / "receipt-first.exe").read_bytes() != (work / "receipt-second.exe").read_bytes()


def nsis(executable, argument, folder):
    # NSIS parses these final path options literally, including spaces.
    command = subprocess.list2cmdline([str(executable), "/S"]) + " " + argument + str(folder)
    subprocess.run(command, timeout=60, check=True)


def exercise(work):
    if not __debug__ or os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        raise RuntimeError("Requires a fresh hosted runner with assertions enabled")
    build(work)
    registered(None)
    for ext in exts:
        if read(classes + ext) is not None or read(choice + "\\" + ext + r"\UserChoice", "ProgId") is not None:
            raise RuntimeError("Refusing to change a pre-existing user default")
    baseline = "Probe." + uuid4().hex
    original = work / "Other Editor.exe"
    shutil.copyfile(work / "receipt-first.exe", original)
    old = work / "舊版 A"
    new = work / "新版 B"
    notes = [work / ("記錄 & 測試 (一) % 😀" + ext) for ext in exts]
    content = "# 筆記\r\n測試 😀  \r\n".encode("utf-8-sig")
    with ExitStack() as stack:
        shell["register"](stack, baseline, original)
        for note in notes:
            note.write_bytes(content)
            shell["set_key"](stack, note.suffix, baseline)
            # Give OpenWithProgids a second owner that must survive removal.
            shell["set_key"](stack, note.suffix + r"\OpenWithProgids", "", baseline)
        shell["refresh"]()
        before = [shell["observe"](ext) for ext in exts]
        assert all(record[0] == baseline for record in before)

        def verify(label, folder=None, version=None):
            registered(folder)
            assert [shell["observe"](ext) for ext in exts] == before
            for note in notes:
                assert read(classes + note.suffix + r"\OpenWithProgids", baseline) == ""
                assert read(choice + "\\" + note.suffix + r"\UserChoice", "ProgId") is None
                handlers = shell["listed"](note.suffix)
                assert original.resolve() in handlers
                for install in (old, new):
                    assert ((install / "gitnotes.exe").resolve() in handlers) == (install == folder)
                if folder:
                    program = folder / "gitnotes.exe"
                    assert program.read_bytes() == (work / f"receipt-{version}.exe").read_bytes()
                    shell["dispatch"](note, program, progid)
                shell["dispatch"](note, original, baseline)
                assert note.read_bytes() == content
            print("PASS", label, "both extensions, registrations, shell delivery and bytes", flush=True)

        verify("baseline")
        for dest, version, label in [(old, "first", "install"), (old, "second", "upgrade"),
                                     (new, "second", "second location")]:
            nsis(work / f"setup-{version}.exe", "/D=", dest)
            verify(label, dest, version)
        nsis(old / "remove.exe", "_?=", old)
        assert not (old / "gitnotes.exe").exists()
        verify("remove stale location", new, "second")
        nsis(new / "remove.exe", "_?=", new)
        assert not (new / "gitnotes.exe").exists()
        verify("remove owner")


if __name__ == "__main__":
    print("Windows", platform.version(), flush=True)
    with TemporaryDirectory(prefix="NSIS 中文 ") as tmp:
        try:
            exercise(Path(tmp).resolve())
        finally:
            shell["refresh"]()
