"""Drive only the isolated test emulator. Credentials never enter argv."""
from pathlib import Path
import hashlib
import secrets
import shlex
import subprocess


def adb(*args, data=None):
    return subprocess.run(["adb", "-s", "emulator-5580", *args], input=data, check=True,
                          stdout=subprocess.PIPE, timeout=90).stdout


class AndroidClient:
    def __init__(self, binary, ports):
        assert adb("shell", "getprop ro.build.version.sdk").strip() == b"36"
        assert adb("shell", "getprop ro.product.cpu.abi").strip() == b"x86_64"
        page = int(adb("shell", "getconf PAGE_SIZE"))
        assert page == 16384
        print("PASS Android 36 x86_64 page size", page, flush=True)
        self.root = "/data/local/tmp/transport-" + secrets.token_hex(8)
        adb("shell", "mkdir -m 700", self.root)
        adb("push", str(binary), self.root + "/client")
        adb("shell", "chmod 700", self.root + "/client")
        actual = adb("shell", "sha256sum", self.root + "/client").split()[0].decode()
        assert actual == hashlib.sha256(binary.read_bytes()).hexdigest()
        print("PASS installed test executable", actual, flush=True)
        for port in ports:
            adb("reverse", f"tcp:{port}", f"tcp:{port}")

    def step(self, args, secret):
        _, stage, url, *paths = args
        assert url.startswith(("https://127.0.0.1:", "ssh://git@127.0.0.1:"))
        target = self.root + "/repo"
        if stage == "wrong-pin":
            target = self.root + "/wrong-" + secrets.token_hex(4)
        adb("shell", "mkdir -p", target)
        command = [self.root + "/client", stage, url]
        for i, path in enumerate(paths):
            name = self.root + "/input" + str(i)
            adb("push", str(path), name)
            command.append(name)
        shell = f"cd {target} && HOME={self.root} " + shlex.join(command)
        out = adb("shell", "-T", shell, data=secret.encode())
        assert f"PASS {stage}" in out.decode()
        print(out.decode().strip(), flush=True)
        if stage != "wrong-pin":
            copy = Path("review-" + stage)
            adb("pull", target + "/.git", str(copy))
            assert all(secret.encode() not in item.read_bytes()
                       for item in copy.rglob("*") if item.is_file())
            subprocess.run(["git", "--git-dir", copy, "fsck", "--full", "--no-progress"],
                           check=True, timeout=30)
            tip = subprocess.check_output(["git", "--git-dir", copy, "rev-parse", "HEAD"]).strip()
            print("Android", stage, tip.decode(), flush=True)
            return tip
