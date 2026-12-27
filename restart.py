"""Start fresh native test processes around each interruption, verify bytes independently."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

INITIAL = "\ufeffdraft  \r\n\told 🌕\r\n".encode()
UPDATED = ("\ufeff" + "測試\tline\r\n" * 8192 + "🌱  \r\n").encode()
PARTIAL = UPDATED[:UPDATED.index("🌱".encode()) + 2]
TEST = "document::restart_after_save_interruption"


def require(ok, stage):
    if not ok:
        raise RuntimeError("Mismatch at " + stage)


def run(binary, simulator, folder, stage, interrupted):
    command = [str(binary), "--exact", TEST, "--ignored", "--nocapture", "--test-threads=1"]
    prefix = ""
    if simulator:
        command = ["xcrun", "simctl", "spawn", simulator, *command]
        prefix = "SIMCTL_CHILD_"
    env = dict(os.environ)
    env[prefix + "NOTE_TEST_ROOT"] = str(folder)
    env[prefix + "NOTE_TEST_STAGE"] = stage
    proc = subprocess.run(command, env=env, encoding="utf-8", stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, timeout=90)
    print(proc.stdout, flush=True)
    marker = "reached" if interrupted else "verified"
    matches = re.findall(rf"{marker} {stage} pid=([0-9]+)\b", proc.stdout)
    require(len(matches) == 1 and int(matches[0]) > 0, stage + " checkpoint")
    require(proc.returncode == (73 if interrupted else 0), stage + " exit " + str(proc.returncode))
    if not interrupted:
        require("1 passed; 0 failed; 0 ignored" in proc.stdout, stage + " result")
    return int(matches[0])


def check(binary, simulator, stage):
    with tempfile.TemporaryDirectory(prefix="save-test-") as tmp:
        root = Path(tmp).resolve()
        note = root / "重開-test.md"
        note.write_bytes(INITIAL)
        pid = run(binary, simulator, root, stage, True)
        published = stage == "published"
        require(note.read_bytes() == (UPDATED if published else INITIAL), stage + " first reopen")
        staged = {p: p.read_bytes() for p in root.iterdir() if p != note}
        expected = [] if published else [PARTIAL if stage == "partial" else UPDATED]
        require(list(staged.values()) == expected, stage + " staging")
        second = run(binary, simulator, root, "resume" if published else "retry", False)
        require(second != pid, stage + " process identity")
        require(note.read_bytes() == (UPDATED + b"after\r\n" if published else UPDATED), stage + " final")
        require({p: p.read_bytes() for p in root.iterdir() if p != note} == staged, stage + " unrelated data")
        print(json.dumps(dict(stage=stage, processes=[pid, second], note_bytes=note.stat().st_size,
                              leftover_bytes=[len(v) for v in expected], passed=True)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--release", action="store_true")
    parser.add_argument("--target")
    parser.add_argument("--simulator")
    args = parser.parse_args()
    if args.binary is None:
        command = ["cargo", "test", "--locked", "--lib", "--no-run", "--message-format=json"]
        if args.release:
            command += ["--release"]
        if args.target:
            command += ["--target", args.target]
        lines = subprocess.check_output(command, encoding="utf-8").splitlines()
        paths = [Path(r["executable"]) for r in map(json.loads, lines)
                 if r.get("reason") == "compiler-artifact" and r.get("executable") and r["profile"]["test"]]
        require(len(paths) == 1, "test binary")
        args.binary = paths[0]
    for stage in ("partial", "synced", "published"):
        check(args.binary.resolve(strict=True), args.simulator, stage)
    from race import check_writers
    for case in ("native", "inplace", "replace", "readonly"):
        check_writers(args.binary.resolve(strict=True), args.simulator, case)
