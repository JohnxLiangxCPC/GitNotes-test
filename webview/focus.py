"""Bind the pinned public draft fixture to WebView2 window events."""
from pathlib import Path
import sys


def desktop_events(source):
    # Reuse the fixture's interrupted-input flag without Android lifecycle events.
    for mobile, desktop, handler in (("gitnotes-android-pause", "blur", "pauseInput"),
                                     ("gitnotes-android-resume", "focus", "resumeInput")):
        for method in ("addEventListener", "removeEventListener"):
            original = f'window.{method}("{mobile}", {handler});'
            if source.count(original) != 1:
                raise ValueError("Expected one draft lifecycle binding")
            source = source.replace(original, original.replace(mobile, desktop))
    # A terminal pagehide may precede blur. Ordinary visibility changes and
    # back-forward cache entry must still allow confirmed input to save.
    start = 'window.addEventListener("blur", pauseInput);'
    stop = 'window.removeEventListener("blur", pauseInput);'
    return source.replace(start, start + """
    const leaving = event => { if (!event.persisted) pauseInput(); };
    window.addEventListener("pagehide", leaving);""").replace(
        stop, stop + ' window.removeEventListener("pagehide", leaving);')


if __name__ == "__main__":
    editor = Path(sys.argv[1]) / "editor.js"
    editor.write_text(desktop_events(editor.read_text(encoding="utf-8")), encoding="utf-8")
