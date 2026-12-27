"""Orchestrate a deterministic edit between staging and the final target check."""
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import time

INITIAL = "\ufeff# 日記  \r\n週一\r\n".encode()
OTHER = "\ufeff# 日記  \r\n週二\r\n".encode()
DRAFT = ("\ufeff# 日記  \r\n" + "草稿\t內容  \r\n" * 4096 + "🌱\r\n").encode()


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def start(binary, simulator, root, case):
    cmd = [str(binary), "--exact", "race::parallel_save", "--ignored", "--nocapture", "--test-threads=1"]
    prefix = ""
    if simulator:
        cmd = ["xcrun", "simctl", "spawn", simulator, *cmd]
        prefix = "SIMCTL_CHILD_"
    env = dict(os.environ)
    env[prefix + "NOTE_RACE_ROOT"] = str(root)
    env[prefix + "NOTE_RACE_CASE"] = case
    return subprocess.Popen(cmd, env=env, encoding="utf-8", stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def finish(proc, case):
    try:
        log = proc.communicate(timeout=90)[0]
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise
    print(log, flush=True)
    matches = re.findall(rf"verified {case} pid=([1-9][0-9]*)\b", log)
    require(proc.returncode == 0 and len(matches) == 1 and "1 passed; 0 failed; 0 ignored" in log, case)
    return int(matches[0])


def checkpoint(proc, marker):
    deadline = time.monotonic() + 90
    while not marker.is_file():
        if proc.poll() is not None:
            print(proc.communicate()[0], flush=True)
            raise RuntimeError("Writer exited before " + marker.name)
        require(time.monotonic() < deadline, "Timeout before " + marker.name)
        time.sleep(.025)


def check_writers(binary, simulator, case):
    with tempfile.TemporaryDirectory(prefix="note-race-") as tmp:
        root = Path(tmp).resolve()
        (root / "fixture").touch()
        notes = root / "notes"
        notes.mkdir()
        note = notes / "競寫 🌱.md"
        note.write_bytes(INITIAL)
        before = note.stat()
        pid = None
        writer = start(binary, simulator, root, case)
        try:
            checkpoint(writer, root / "ready")
            stage, = [p for p in notes.iterdir() if p != note]
            require(re.fullmatch(r"\.tmp[A-Za-z0-9]{6}", stage.name) and
                    stage.read_bytes() == DRAFT and note.read_bytes() == INITIAL, "staged bytes")
            if case == "native":
                pid = finish(start(binary, simulator, root, "peer"), "peer")
            elif case == "readonly":
                note.chmod(stat.S_IREAD)
            else:
                if case == "inplace":
                    note.write_bytes(OTHER)
                elif case == "replace":
                    new = root / "replacement"
                    new.write_bytes(INITIAL)
                    # MoveFileEx can reject replacement of an open destination
                    # on Windows. Move it aside first, without deleting either
                    # file. The paused writer resumes only after both renames.
                    if os.name == "nt":
                        prior = root / "prior"
                        note.rename(prior)
                        require(prior.read_bytes() == INITIAL, "relocated original")
                    new.replace(note)
                else:
                    raise ValueError("Unexpected test")
                os.utime(note, ns=(before.st_atime_ns, before.st_mtime_ns))
                require(note.stat().st_mtime_ns == before.st_mtime_ns, "mtime not preserved")
            replaced = case in ("native", "replace")
            expected = OTHER if case in ("native", "inplace") else INITIAL
            changed = note.stat()
            require(os.path.samestat(changed, before) != replaced, "wrong file identity")
            require(note.read_bytes() == expected and changed.st_size == before.st_size
                    and stage.read_bytes() == DRAFT, "wrong input before release")
            (root / "continue").touch()
            if case == "readonly":
                checkpoint(writer, root / "blocked")
                require(not stage.exists() and note.read_bytes() == INITIAL, "blocked write cleanup")
                note.chmod(before.st_mode)
                (root / "restored").touch()
            first = finish(writer, case)
            require(first != pid, "expected distinct writers")
            final = {note.name: DRAFT} if case == "readonly" else {note.name: expected, "副本.md": DRAFT}
            require({p.name: p.read_bytes() for p in notes.iterdir()} == final, "final files")
            if case != "readonly":
                require(os.path.samestat(changed, note.stat()) and not note.samefile(notes / "副本.md"),
                        "winner replaced or copy linked")
            print(json.dumps(dict(case=case, writer=first, peer=pid, draft_bytes=len(DRAFT),
                                  files=len(final), passed=True)), flush=True)
        finally:
            if writer.poll() is None:
                writer.kill()
                writer.communicate()
            if note.exists():
                note.chmod(before.st_mode)
