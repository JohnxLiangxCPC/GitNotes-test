"""Run native git2 clients on both iOS simulator families against host-only Gitea."""
import json
import os
import subprocess
import sys
from pathlib import Path


def sim(*args):
    return subprocess.check_output(["xcrun", "simctl", *args], timeout=600, text=True)


binary = Path(sys.argv[1]).resolve(strict=True)
devices = json.loads(sim("list", "devices", "available", "-j"))["devices"]
failed = []
retry = sys.argv[2:] == ["--ipad-https"]
switch = sys.argv[2:] == ["--switch"]
assert retry or switch or len(sys.argv) == 2
methods = ("switch",) if switch else ("https",) if retry else ("https", "ssh")
for family in (("iPad",) if retry else ("iPhone", "iPad")):
    choices = [(tuple(map(int, key.split(".iOS-")[1].split("-"))), item["name"], item["udid"])
               for key, items in devices.items() if ".iOS-" in key for item in items
               if item["state"] == "Shutdown" and item["name"].startswith(family)]
    version, name, device = max(choices)
    print("Simulator", name, version, flush=True)
    try:
        sim("bootstatus", device, "-b")
        env = dict(os.environ, FIXTURE_SIMULATOR=device, FIXTURE_BINARY=str(binary))
        for method in methods:
            print("Starting", family, method, flush=True)
            args = [sys.executable, "-u", "forge/run.py"]
            if method != "https":
                args.append("--" + method)
            result = subprocess.run(args, env=env, timeout=420)
            if result.returncode:
                failed.append((family, method))
            else:
                print("PASS", family, method, flush=True)
    finally:
        sim("shutdown", device)
if failed:
    raise RuntimeError(f"Unverified transports {failed}")
