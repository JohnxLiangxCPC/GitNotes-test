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
assert api in (24, 36)
if not __debug__:
    raise RuntimeError("assertions required")


def adb(*args, check=True):
    return subprocess.run(['adb', '-s', 'emulator-5580', *args],
                          check=check, stdout=subprocess.PIPE, timeout=60).stdout


def shell(*args):
    return adb('shell', *args).decode().strip()


def cat(name):
    # Use shell v2, without a terminal, for exit status and separate stderr.
    return adb('shell', '-T', 'run-as', package, 'cat', 'files/' + name)


def check_file(name, expected):
    path = 'files/notes/' + name
    digest = sha256(expected).hexdigest()
    before = shell('run-as', package, 'sha256sum', path).split()[0]
    count = int(shell('run-as', package, 'stat', '-c', '%s', path))
    print('DEVICE', name, count, before, flush=True)
    assert count == len(expected) and before == digest
    # Limit each ADB transfer. Require every block, even the short tail,
    # and verify both the assembled bytes and the file still on the device.
    size = 1024 * 1024
    actual = bytearray()
    for offset in range(0, count, size):
        block = adb('shell', '-T', 'run-as', package, 'dd', 'if=' + path,
                    f'bs={size}', f'skip={offset // size}', 'count=1')
        assert block == expected[offset:offset + size], (name, offset, len(block))
        actual.extend(block)
    after = shell('run-as', package, 'sha256sum', path).split()[0]
    print('HOST', name, len(actual), sha256(actual).hexdigest(), 'AFTER', after, flush=True)
    assert before == digest == after and count == len(expected), 'on-device file mismatch'
    assert actual == expected, 'transport bytes differ from the verified file'


def processes():
    rows = shell('ps', *(['-A'] if api >= 26 else [])).splitlines()
    assert any(row.split()[-1:] in (['init'], ['/init']) for row in rows)
    return [int(row.split()[1]) for row in rows if row.split()[-1:] == [package]]


def wait_ready(phase):
    end = time.monotonic() + 120
    while time.monotonic() < end:
        entries = shell('run-as', package, 'ls', 'files').split()
        if f'ready{phase}' in entries and cat(f'ready{phase}') == b'ok':
            return
        if 'failure' in entries:
            raise RuntimeError(cat('failure')[:200])
        time.sleep(1)
    print('Probe markers:', entries, 'running:', processes(), flush=True)
    raise TimeoutError(phase)


def check_notes(phase):
    entries = set(shell('run-as', package, 'ls', '-a', 'files/notes').split()) - {'.', '..'}
    known = {'note.md'} if phase == 1 else {'note.md', 'copy.md'}
    stage, = entries - known
    assert re.fullmatch(r'\.tmp[A-Za-z0-9]{6}', stage), entries
    assert known <= entries
    check_file('note.md', original)
    check_file(stage, edit)
    if phase > 1:
        check_file('copy.md', edit)
    return stage


assert shell('getprop', 'ro.build.version.sdk') == str(api)
assert shell('getprop', 'ro.product.cpu.abi') == 'x86_64'
pagesize = int(shell('getconf', 'PAGE_SIZE')) if api == 36 else None
print(f'Android getconf PAGE_SIZE={pagesize}', flush=True)
assert api == 24 or pagesize == 16384
assert b'Success' in adb('install', '--no-incremental', str(apk))
installed = shell('pm', 'path', package)
assert re.fullmatch(r'package:/data/app/[A-Za-z0-9~_./+=-]+/base\.apk', installed), installed
assert adb('shell', '-T', 'cat', installed.removeprefix('package:')) == apk.read_bytes()
prefix = '\ufeff# 測試 🌿  \r\n'.encode()
original = prefix + b'x' * (10_000_000 - len(prefix) - 2) + b'\r\n'
edit = original + b'LocalEdit'
pids, uids, stages = [], set(), set()
for step in range(1, 4):
    print(f'Starting step {step}', flush=True)
    start = shell('am', 'start', '-W', '--user', '0', '-n', package + '/.Probe',
                  '--ei', 'phase', str(step))
    assert 'Status: ok' in start, start
    wait_ready(step)
    pid, uid, process_page = map(int, cat(f'process{step}').split())
    if pagesize is None:
        assert api == 24 and process_page == 4096
        pagesize = process_page
    assert process_page == pagesize, process_page
    running = processes()
    assert pid not in pids and running == [pid], (pid, running)
    assert uid >= 10000 and uid == int(shell('run-as', package, 'id', '-u'))
    pids.append(pid)
    uids.add(uid)
    stages.add(check_notes(step))
    assert processes() == [pid]
    shell('am', 'force-stop', '--user', '0', package)
    for _ in range(40):
        if not processes():
            break
        time.sleep(0.25)
    assert not processes()
    stages.add(check_notes(step))
    print(f'Step {step} matched before and after force-stop', flush=True)

assert len(stages) == len(uids) == 1
print('STORAGE_RESULT', json.dumps(dict(
    api=api, page_bytes=pagesize, build=shell('getprop', 'ro.build.id'), pids=pids, uid=uids.pop(),
    apk=sha256(apk.read_bytes()).hexdigest(), original=sha256(original).hexdigest(),
    edit=sha256(edit).hexdigest(), sizes=[100000, 1000000, 10000000],
    late_edit=True, late_permissions=True, late_append=True, late_equal_size=True, race_rounds=8, lock_retry=True, same_mtime_retry=True, byte_checks=6)))
