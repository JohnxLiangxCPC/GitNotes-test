"""Exercise Windows shell dispatch on random, disposable file types only."""
import ctypes as c
from ctypes import wintypes as w
from contextlib import ExitStack
import os
from pathlib import Path
import platform
import time
from subprocess import run
from tempfile import TemporaryDirectory
from uuid import uuid4
import winreg

shell = c.WinDLL("shell32", use_last_error=True)
query = c.WinDLL("shlwapi").AssocQueryStringW
query.argtypes = [w.DWORD, c.c_int, w.LPCWSTR, w.LPCWSTR, w.LPWSTR, c.POINTER(w.DWORD)]
query.restype = c.c_long
shell.SHChangeNotify.argtypes = [c.c_long, w.UINT, c.c_void_p, c.c_void_p]
shell.SHChangeNotify.restype = None

# No interaction, network or real editor. Save the argument receipt beside
# this synthetic executable, never write to the note supplied by the shell.
STUB = """
using System;
using System.IO;
using System.Reflection;
class Receipt {
    public static int Main(string[] args) {
        if (args.Length != 1 || !File.Exists(args[0])) return 17;
        File.WriteAllText(Assembly.GetExecutingAssembly().Location + ".txt", args[0]);
        return 0;
    }
}
"""


class Execute(c.Structure):
    _fields_ = [
        ("size", w.DWORD), ("mask", w.ULONG), ("hwnd", w.HWND), ("verb", w.LPCWSTR),
        ("file", w.LPCWSTR), ("params", w.LPCWSTR), ("dir", w.LPCWSTR), ("show", c.c_int),
        ("instance", w.HINSTANCE), ("ids", c.c_void_p), ("cls", w.LPCWSTR),
        ("key", w.HKEY), ("hotkey", w.DWORD), ("icon", w.HANDLE), ("process", w.HANDLE),
    ]


class ChoiceRequired(Exception):
    pass


def dispatch(note, exe, progid=None):
    launch = shell.ShellExecuteExW
    launch.argtypes = [c.POINTER(Execute)]
    launch.restype = w.BOOL
    receipt = Path(str(exe) + ".txt")
    assert not receipt.exists()
    # Synchronous dispatch, no dialog, explicit class only for the alternate.
    args = Execute(size=c.sizeof(Execute), mask=0x100 | 0x400 | 0x40 | bool(progid),
                   file=str(note), verb="open", cls=progid)
    if not launch(c.byref(args)):
        raise c.WinError(c.get_last_error())
    import _winapi
    # A shell broker may return success without a process handle. Require a
    # new receipt even then. The caller removes it after every check.
    if args.process:
        try:
            assert _winapi.WaitForSingleObject(args.process, 15000) == 0
            assert _winapi.GetExitCodeProcess(args.process) == 0
        finally:
            _winapi.CloseHandle(args.process)
    else:
        print("No process handle, checking independent receipt", flush=True)
        for _ in range(100):
            if receipt.is_file() and receipt.stat().st_size > 0:
                break
            time.sleep(0.05)
        else:
            chooser = run(["powershell.exe", "-NoProfile", "-Command",
                           "if (Get-Process -Name OpenWith -ErrorAction SilentlyContinue) {exit 0} else {exit 1}"])
            if not progid and chooser.returncode == 0:
                raise ChoiceRequired("OpenWith running without a receipt")
            raise AssertionError("Missing launch receipt without any sign of the chooser")
    actual = receipt.read_text(encoding="utf-8-sig")
    received = Path(actual)
    assert received.is_absolute() and received.name == note.name
    assert note.samefile(received) and str(received.resolve(strict=True)) == str(note.resolve(strict=True))
    if actual != str(note):
        print("Shell expanded the parent path; identity and Unicode name verified", flush=True)
    receipt.unlink()


def listed(ext):
    """Ask the shell which apps it offers, independently of the ProgID query."""
    ole = c.OleDLL("ole32")
    ole.CoInitializeEx(None, 2)
    try:
        return enumerate_handlers(ext)
    finally:
        ole.CoUninitialize()


def enumerate_handlers(ext):
    ptr = c.c_void_p
    free = c.WinDLL("ole32").CoTaskMemFree
    free.argtypes = [ptr]
    free.restype = None

    def method(instance, slot, *args):
        table = c.cast(instance, c.POINTER(c.POINTER(ptr))).contents
        return c.WINFUNCTYPE(c.c_long, ptr, *args)(table[slot])

    start = shell.SHAssocEnumHandlers
    start.argtypes = [w.LPCWSTR, c.c_int, c.POINTER(ptr)]
    start.restype = c.c_long
    it = ptr()
    assert start(ext, 0, c.byref(it)) == 0 and it.value
    names = set()
    try:
        while True:
            # IEnumAssocHandlers::Next, one IAssocHandler per iteration
            item, count = ptr(), w.ULONG()
            status = method(it, 3, w.ULONG, c.POINTER(ptr), c.POINTER(w.ULONG))(
                it, 1, c.byref(item), c.byref(count))
            if status == 1 and not count.value:
                return names
            assert status == 0 and count.value == 1 and item.value
            name = ptr()
            try:
                # IAssocHandler::GetName returns a CoTaskMem-allocated string.
                if method(item, 3, c.POINTER(ptr))(item, c.byref(name)) == 0 and name.value:
                    names.add(Path(c.wstring_at(name.value)).resolve())
            finally:
                free(name)
                method(item, 2)(item)
    finally:
        method(it, 2)(it)


def observe(ext):
    result = []
    for field in (20, 1):  # Effective ProgID and command
        value = c.create_unicode_buffer(32768)
        count = w.DWORD(len(value))
        code = query(0, field, ext, None, value, c.byref(count))
        if code or not value.value:
            raise RuntimeError(f"Cannot read association field {field}, HRESULT {code:#x}")
        result.append(value.value)
    return result


def set_key(stack, key, value, name=""):
    root = winreg.HKEY_CURRENT_USER
    path = r"Software\Classes"
    for component in key.split("\\"):
        path += "\\" + component
        try:
            winreg.OpenKey(root, path).Close()
        except FileNotFoundError:
            winreg.CreateKey(root, path).Close()
            stack.callback(winreg.DeleteKey, root, path)
    with winreg.OpenKey(root, path, 0, winreg.KEY_SET_VALUE) as target:
        winreg.SetValueEx(target, name, 0, winreg.REG_SZ, value)
    stack.callback(delete_value, path, name)


def delete_value(path, name):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
        winreg.DeleteValue(key, name)


def register(stack, progid, exe):
    set_key(stack, progid, "Shell receipt probe")
    set_key(stack, progid + r"\shell\open\command", f'"{exe}" "%1"')


def refresh():
    shell.SHChangeNotify(0x08000000, 0x1000, None, None)


def test(folder):
    import shutil
    tag = uuid4().hex[:12]
    first, other = "Default." + tag, "Candidate." + tag
    original, candidate = folder / "First App.exe", folder / "Other App.exe"
    source = folder / "receipt.cs"
    source.write_text(STUB, encoding="ascii")
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    run([compiler, "/nologo", "/target:winexe", "/out:" + str(original), source], check=True)
    shutil.copyfile(original, candidate)
    content = "# 測試\r\n😀  \r\n".encode("utf-8-sig")
    extensions = [".a" + tag, ".b" + tag]
    notes = [folder / ("筆記 A & B (一) % 😀" + ext) for ext in extensions]
    with ExitStack() as base:
        register(base, first, original)
        for note in notes:
            note.write_bytes(content)
            set_key(base, note.suffix, first)
        refresh()
        defaults = [observe(ext) for ext in extensions]
        assert all(p == first for p, command in defaults)
        for note in notes:
            dispatch(note, original)
            assert candidate.resolve() not in listed(note.suffix)
        print("Two synthetic default handlers verified", flush=True)
        with ExitStack() as alternate:
            register(alternate, other, candidate)
            for ext in extensions:
                set_key(alternate, ext + r"\OpenWithProgids", "", other)
            refresh()
            assert [observe(ext) for ext in extensions] == defaults
            for note in notes:
                handlers = listed(note.suffix)
                print("Listed handlers: original", original.resolve() in handlers,
                      "alternate", candidate.resolve() in handlers, flush=True)
                assert candidate.resolve() in handlers
                dispatch(note, candidate, other)
                dispatch(note, original, observe(note.suffix)[0])
                assert note.read_bytes() == content
            print("Both explicit class launches preserved both file identities, names and bytes", flush=True)
            # No Explorer UserChoice exists for these invented extensions.
            # Keep effective registrations and interactive user choice distinct.
            try:
                dispatch(notes[0], original)
                print("Unqualified launch also produced a default receipt", flush=True)
            except ChoiceRequired:
                print("::warning::OpenWith running, no default receipt while two apps were registered. Interactive choice pending.", flush=True)
            assert [observe(ext) for ext in extensions] == defaults
        refresh()
        assert [observe(ext) for ext in extensions] == defaults
        for note in notes:
            dispatch(note, original)
            assert candidate.resolve() not in listed(note.suffix)
            assert note.read_bytes() == content
        print("Default handlers survived alternate removal", flush=True)


if __name__ == "__main__":
    print(platform.version(), flush=True)
    with TemporaryDirectory(prefix="Shell probe 中文 ") as tmp:
        try:
            test(Path(tmp))
        finally:
            refresh()
