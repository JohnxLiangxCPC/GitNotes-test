from pathlib import Path
import json
import time
import subprocess
from uuid import UUID


def simulators(devices, sdk):
    for family in ("iPhone", "iPad"):
        choices = []
        for runtime, entries in devices.items():
            if ".iOS-" not in runtime:
                continue
            version = tuple(map(int, runtime.split(".iOS-")[1].split("-")))
            if version[:2] > sdk[:2] or version[:2] < (15, 4):
                continue
            for entry in entries:
                model = entry.get("deviceTypeIdentifier", "")
                if model.startswith(f"com.apple.CoreSimulator.SimDeviceType.{family}-"):
                    choices.append((version, model, runtime))
        if not choices:
            raise ValueError(f"Install an available {family} simulator matching this Xcode SDK")
        _, model, runtime = max(choices, key=lambda choice: choice[0])
        yield family, model, runtime


def check(app):
    def output(*args):
        return subprocess.check_output(args, text=True).strip()

    sim = ("xcrun", "simctl")
    sdk = tuple(map(int, output("xcrun", "--sdk", "iphonesimulator", "--show-sdk-version").split(".")))
    devices = json.loads(output(*sim, "list", "devices", "available", "-j"))["devices"]
    plans = list(simulators(devices, sdk))
    for family, model, runtime in plans:
        print(f"Testing {model} on {runtime}", flush=True)
        device = str(UUID(output(*sim, "create", f"Test {family}", model, runtime))).upper()
        bundle = "org.example.probe"
        try:
            subprocess.run([*sim, "bootstatus", device, "-b"], check=True, timeout=300)
            subprocess.run([*sim, "install", device, app], check=True)
            marker = Path(output(*sim, "get_app_container", device, bundle, "data")) / "Documents/checked.txt"
            for expected in ("已寫入", "已讀回"):
                pid = int(output(*sim, "launch", device, bundle).split()[-1])
                for i in range(60):
                    if marker.is_file() and marker.read_text()==f"{pid} {expected}":
                        break
                    time.sleep(1)
                else:
                    raise RuntimeError("Missing WebView confirmation")
                print(f"{family}: process {pid} WebView Git check {expected}", flush=True)
                subprocess.run([*sim, "terminate", device, bundle], check=True)
        finally:
            subprocess.run([*sim, "shutdown", device], check=False)
            subprocess.run([*sim, "delete", device], check=True)


if __name__ == "__main__":
    import sys
    check(Path(sys.argv[1]).resolve())
