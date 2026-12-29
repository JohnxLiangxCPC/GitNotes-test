"""Require one fresh nonce and a matching simctl process ID for each launch."""
import os, secrets, subprocess, sys, time
from pathlib import Path

udid, app = sys.argv[1:]
bundle = "invalid.fixture.credentialprobe"

def sim(*args, env=None):
    return subprocess.check_output(["xcrun","simctl",args[0],udid,*args[1:]],
                                   env=env, text=True, timeout=300).strip()

sim("install", app)
receipt = Path(sim("get_app_container", bundle, "data")) / "Documents" / "receipt"
pids = set()
def run(phase):
    nonce = secrets.token_hex(16)
    env = dict(os.environ, SIMCTL_CHILD_PROBE_PHASE=phase, SIMCTL_CHILD_PROBE_NONCE=nonce)
    message = sim("launch", bundle, env=env)
    try:
        name, pid = message.split(": ")
        assert name == bundle and pid.isdigit() and pid not in pids
        pids.add(pid)
        for _ in range(600):
            if receipt.exists():
                status, returned, process = receipt.read_text().split()
                if returned == nonce:
                    assert process == pid and status == "pass", phase
                    print("passed ios", phase, flush=True)
                    return
            time.sleep(0.2)
        raise TimeoutError(phase)
    finally:
        sim("terminate", bundle)

try:
    run("empty")
    try:
        for phase in ("store", "rotate", "remove", "verify", "empty"):
            run(phase)
    finally:
        run("cleanup")
        run("empty")
finally:
    sim("uninstall", bundle)
