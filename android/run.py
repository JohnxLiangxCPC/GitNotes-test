"""Check only the disposable probe on the dedicated CI emulator."""
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import time

api, apk = int(sys.argv[1]), Path(sys.argv[2])
package = 'dev.note.storageprobe'
assert api in (35, 36)
if not __debug__:
    raise RuntimeError("assertions required")


def adb(*args, check=True):
    return subprocess.run(['adb', '-s', 'emulator-5580', *args],
                          check=check, stdout=subprocess.PIPE, timeout=60).stdout


def shell(*args):
    return adb('shell', *args).decode().strip()


assert shell('getprop', 'ro.build.version.sdk') == str(api)
assert shell('getprop', 'ro.product.cpu.abi') == 'x86_64'
pagesize = int(shell('getconf', 'PAGE_SIZE'))
print(f'Android getconf PAGE_SIZE={pagesize}', flush=True)
assert api == 35 or pagesize == 16384
assert b'Success' in adb('install', '-t', '--no-incremental', str(apk))
installed = shell('pm', 'path', package)
assert re.fullmatch(r'package:/data/app/[A-Za-z0-9~_./+=-]+/base\.apk', installed), installed
assert adb('shell', '-T', 'cat', installed.removeprefix('package:')) == apk.read_bytes()
print("Installed test APK", sha256(apk.read_bytes()).hexdigest(), flush=True)
body = '\ufeff# 筆記 🌱  \r\n\r\n原文\r\n\r\n{{未知}} e\u0301\t  '
pids = set()


def verify(phase):
    def check(name, expected):
        data = adb('shell', '-T', 'run-as', package, 'cat', "'files/工作區 🌱/" + name + "'")
        assert data == expected.encode(), name
        print(phase, name, len(data), sha256(data).hexdigest()[:12], flush=True)
    check('離線 空格 #%.md', body.replace('原文', '新版' if phase == 1 else '外部'))
    check('保留.md', '旁邊的筆記')
    if phase == 3:
        check('救援副本.md', body.replace('原文', '草稿'))


for phase in (1, 2, 3):
    start = shell('am', 'start', '-W', '--user', '0', '-n', package + '/.Probe',
                  '--ei', 'phase', str(phase))
    assert 'Status: ok' in start, start
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        entries = shell('run-as', package, 'ls', 'files').split()
        if 'failure' in entries:
            raise RuntimeError(shell('run-as', package, 'cat', 'files/failure'))
        if f'done{phase}' in entries:
            assert 'reply' not in entries and 'input' not in entries
            break
        if not adb('shell', 'pidof', package, check=False).strip():
            raise RuntimeError("app exited before checkpoint")
        time.sleep(.5)
    else:
        print(shell('logcat', '-d', '-s', 'EditorFixture:I', 'EditorProgress:I')[-1200:])
        raise TimeoutError(phase)
    pid = shell('run-as', package, 'cat', f'files/done{phase}')
    assert pid.isdigit() and pid not in pids and pid == shell('pidof', package)
    pids.add(pid)
    print(shell('logcat', '-d', '-s', 'EditorFixture:I')[-720:])
    verify(phase)
    shell('am', 'force-stop', '--user', '0', package)
    for _ in range(30):
        if not adb('shell', 'pidof', package, check=False).strip():
            break
        time.sleep(.2)
    else:
        raise RuntimeError('app process survived')
    verify(phase)
    print(f'PASS phase {phase} process {pid} before and after force-stop', flush=True)
