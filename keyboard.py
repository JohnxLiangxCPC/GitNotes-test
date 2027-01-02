"""Synthetic text fields in a disposable Xvfb session. No app, accounts or user files."""
import json
import os
from pathlib import Path
from select import select
import subprocess
import sys
from time import sleep

ROOT = Path(__file__).resolve().parent
BATCH = 20
WINDOW = 600
ROUNDS = 6 * WINDOW
DETACHED = ("editable", "controlled")
KEYBOARD = ("keys", *DETACHED)


def host(mode):
    import gi
    gi.require_version("WebKit2", "4.1")
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk, WebKit2

    print("WebKitGTK", WebKit2.get_major_version(), WebKit2.get_minor_version(),
          WebKit2.get_micro_version(), file=sys.stderr, flush=True)
    view = WebKit2.WebView()
    window = Gtk.Window()
    window.set_title("GitNotesPanelInput")
    window.add(view)
    window.show_all()
    window.present()
    view.grab_focus()
    index = 0
    command = f"nextRound({json.dumps(mode)})"

    def checkpoint():
        # Keep GTK responsive while the parent samples or waits for idle.
        GLib.io_add_watch(sys.stdin, GLib.IO_IN | GLib.IO_HUP, resume)
        print(index, flush=True)

    def resume(*_):
        request = sys.stdin.readline()
        if request == "objects\n" and mode in DETACHED and index == ROUNDS:
            view.evaluate_javascript("liveObjects()", -1, None, None, None, objects)
        elif request == "history\n" and index == ROUNDS:
            view.evaluate_javascript("undoBatch()", -1, None, None, None, history)
        elif request == "edit\n" and index == ROUNDS:
            view.evaluate_javascript("editAfterUndo(undos > 0)", -1, None, None, None, history)
        elif request != "next\n":
            Gtk.main_quit()
        else:
            view.evaluate_javascript(command, -1, None, None, None, done)
        return False

    def objects(webview, result, *_):
        counts = webview.evaluate_javascript_finish(result).to_string()
        GLib.io_add_watch(sys.stdin, GLib.IO_IN | GLib.IO_HUP, resume)
        print(counts, flush=True)

    def history(webview, result, *_):
        try:
            total = webview.evaluate_javascript_finish(result)
            if total.to_string() in ("blocked", "cleared", "empty", "detached"):
                print(total.to_string(), flush=True)
            else:
                count, focus = json.loads(total.to_string())
                print("undo", count, focus, flush=True)
            GLib.io_add_watch(sys.stdin, GLib.IO_IN | GLib.IO_HUP, resume)
        except Exception:
            Gtk.main_quit()
            raise

    def done(webview, result, *_):
        try:
            value = webview.evaluate_javascript_finish(result)
            if mode in KEYBOARD and value.is_number() and value.to_double() == 0:
                print("keys", index, flush=True)
            elif mode not in KEYBOARD:
                complete(value)
            else:
                raise RuntimeError("Missing keyboard readiness")
        except Exception:
            Gtk.main_quit()
            raise

    def complete(value):
        nonlocal index
        if not value.is_number() or value.to_double() != index + 1:
            Gtk.main_quit()
            return
        index += 1
        if index % BATCH:
            view.evaluate_javascript(command, -1, None, None, None, done)
        else:
            checkpoint()

    def loaded(_, status):
        if status == WebKit2.LoadEvent.FINISHED:
            checkpoint()

    view.connect("load-changed", loaded)
    view.connect("web-process-terminated", lambda *_: Gtk.main_quit())
    if mode in KEYBOARD:
        manager = view.get_user_content_manager()
        manager.connect("script-message-received::checked",
                        lambda _, result: complete(result.get_js_value()))
        if not manager.register_script_message_handler("checked"):
            raise RuntimeError("Failed to register keyboard acknowledgement")
    view.load_html((ROOT / "panels.html").read_text(), None)
    Gtk.main()


def batch_inputs(mode, start, expect):
    if mode not in KEYBOARD and mode != "chars":
        return BATCH * 3
    count = 0
    for number in range(start, start + BATCH):
        text = (f"note{number:04d}" if mode in DETACHED else
                "".join(f"item{i}Round{number}" for i in range(3)))
        count += len(text)
        if mode in KEYBOARD:
            # Never type data supplied by the page. A request authorizes
            # only the next known round in this private Xvfb session.
            expect(f"keys {number}")
            subprocess.run(["xdotool", "type", "--delay", "0", text], check=True, timeout=5)
    return count


def renderer(pid):
    candidates = []
    for root in Path("/proc").iterdir():
        if not root.name.isdecimal():
            continue
        try:
            if os.getsid(int(root.name)) != pid or not (root / "comm").read_text().startswith("WebKitWeb"):
                continue
            started = (root / "stat").read_text().rsplit(")", 1)[1].split()[19]
            counters = (root / "smaps_rollup").read_text().splitlines()
            memory, = [int(line.split()[1]) for line in counters if line.startswith("Pss_Anon:")]
            candidates.append(((root.name, started), memory))
        except ProcessLookupError:
            continue
    if len(candidates) != 1:
        raise RuntimeError("Expected one renderer")
    return candidates[0]


def exercise(mode):
    app = subprocess.Popen([sys.executable, __file__, "--host", mode], stdin=subprocess.PIPE,
                           stdout=subprocess.PIPE, start_new_session=True, text=True)
    identity = None
    inputs = 0

    def receive():
        if not select([app.stdout], [], [], 45)[0]:
            raise RuntimeError("Checkpoint timeout")
        return app.stdout.readline()

    def expect(message):
        if receive() != message + "\n":
            raise RuntimeError(f"Missing checkpoint at {message}")

    def sample(phase):
        nonlocal identity
        current, memory = renderer(app.pid)
        if identity is not None and current != identity:
            raise RuntimeError("Renderer restarted")
        identity = current
        print(mode, phase, index, "insertions", inputs, "Pss_Anon_KiB", memory, flush=True)

    try:
        for index in range(0, ROUNDS + 1, BATCH):
            expect(str(index))
            if not index:
                subprocess.run(["xdotool", "search", "--sync", "--onlyvisible", "--name",
                                "^GitNotesPanelInput$", "windowfocus", "--sync"],
                               timeout=5, check=True)
                sample("baseline")
            elif index % WINDOW == 0:
                sample("active")
                sleep(15)
                sample("idle")
            if index < ROUNDS:
                sleep(0.1 if index else 0.5)
                print("next", file=app.stdin, flush=True)
                inputs += batch_inputs(mode, index, expect)
        if inputs != (ROUNDS * 8 if mode in DETACHED else 10800 if mode == "keep" else 147870):
            raise RuntimeError("Unexpected input count")
        if mode in DETACHED:
            print("objects", file=app.stdin, flush=True)
            nodes, kept, released, control = json.loads(receive())
            print(mode, "first 20 still live: node, owner, released, control",
                  nodes, kept, released, control, flush=True)
            if control or released or kept != nodes:
                raise RuntimeError("Detached owner was not released or collection was inconclusive")
        depth = {"editable": ROUNDS, "controlled": 0}.get(mode, ROUNDS * 3)
        for total in range(60, depth + 1, 60) if depth else [0]:
            print("history", file=app.stdin, flush=True)
            kind, count, focus = receive().split()
            if kind != "undo" or count != str(total) or focus not in ("body", "probe"):
                raise RuntimeError("Unexpected undo count or focus")
            if mode in DETACHED and focus != "probe":
                raise RuntimeError("Removed content took focus")
        sample("after_undo")
        sleep(15)
        sample("idle_with_redo")
        print("edit", file=app.stdin, flush=True)
        outcome = receive().strip()
        target = "detached" if mode in DETACHED else "blocked"
        if outcome not in (("cleared", target) if depth else ("empty",)):
            raise RuntimeError("Incorrect prior redo disposition")
        sleep(15)
        sample("idle_after_edit")
        print("PASS new edit, undo, redo and unchanged fields, older redo", outcome, flush=True)
        print("PASS", mode, "undo steps", total, "focus", focus, "probe unchanged", flush=True)
        print("PASS", mode, ROUNDS, inputs, flush=True)
    finally:
        app.stdin.close()
        try:
            app.wait(timeout=5)
        except subprocess.TimeoutExpired:
            app.kill()
            app.wait()


if __name__ == "__main__":
    if sys.argv[-1] not in ("keep", "chars", *KEYBOARD):
        raise SystemExit("Expected keep, chars, keys, editable or controlled")
    if sys.argv[1:-1] == ["--host"]:
        host(sys.argv[-1])
    elif len(sys.argv) == 2:
        exercise(sys.argv[1])
    else:
        raise SystemExit("Unexpected arguments")
