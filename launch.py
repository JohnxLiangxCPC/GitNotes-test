from pathlib import Path
import json
import shutil
import subprocess
from tempfile import TemporaryDirectory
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


def check(app, source):
    def output(*args):
        return subprocess.check_output(args, text=True).strip()

    sim = ("xcrun", "simctl")
    sdk = tuple(map(int, output("xcrun", "--sdk", "iphonesimulator", "--show-sdk-version").split(".")))
    devices = json.loads(output(*sim, "list", "devices", "available", "-j"))["devices"]
    plans = list(simulators(devices, sdk))
    with TemporaryDirectory() as work:
        project = Path(work) / "Smoke.xcodeproj"
        shutil.copytree(source, work, dirs_exist_ok=True)
        subprocess.run(["xcodegen", "generate"], cwd=work, check=True)
        for family, model, runtime in plans:
            print(f"Testing {model} on {runtime}", flush=True)
            device = str(UUID(output(*sim, "create", f"Test {family}", model, runtime))).upper()
            try:
                subprocess.run([*sim, "bootstatus", device, "-b"], check=True, timeout=240)
                subprocess.run([*sim, "install", device, app], check=True)
                subprocess.run(["xcodebuild", "-project", project, "-scheme", "Smoke",
                                "-destination", f"platform=iOS Simulator,id={device}",
                                "-derivedDataPath", Path(work) / family,
                                "-resultBundlePath", Path(work) / f"{family}.xcresult",
                                "-parallel-testing-enabled", "NO", "test"], check=True, timeout=600)
                summary = json.loads(output("xcrun", "xcresulttool", "get", "test-results",
                                            "summary", "--path", Path(work) / f"{family}.xcresult"))
                print(family, summary["result"], summary["totalTestCount"], summary["passedTests"])
                assert summary["passedTests"] == summary["totalTestCount"] == 1
            finally:
                subprocess.run([*sim, "shutdown", device], check=False)
                subprocess.run([*sim, "delete", device], check=True)


if __name__ == "__main__":
    import sys
    check(Path(sys.argv[1]).resolve(), Path("Smoke").resolve())
