"""Use the public marked-text history control in a disposable Android bundle."""
from hashlib import sha256
from pathlib import Path
import shutil
import sys

source = Path(__file__).resolve().parent
dest = Path(sys.argv[1])
original = (source / "editor.js").read_bytes()
if sha256(original).hexdigest() != "3fa883b5eda6a14edbfe02da306f7f417d033b04f3a4084d3ff27226ce8d4cef":
    raise SystemExit("Unexpected editor fixture, check the bundled symbols")

# Reuse the same CodeMirror classes and public history.js as the Apple fixture.
body = original.decode()
start = body.index("function Oy(e, n, i) {")
end = body.index("let d, f = t(u.contentDOM);", start)
tail = body.index("let p = /* @__PURE__ */ new WeakSet();", end)
head = body[start:end].replace("{", "{ const restoreHistory = new Fe(); let finishCancellation;", 1)
head = head.replace("Sy.of(Ty()),", """Sy.of(Ty()),
    I.domEventObservers({
        keydown(event) {
            if (!event.isComposing && event.keyCode !== 229) finishCancellation?.();
        },
    }),
    restoreHistory.of([]),""", 1)
control = (source / "history.js").read_text()
dest.mkdir()
(dest / "editor.js").write_text(body[:start] + head +
    "{ const view = u, Text = C, historyField = nf, compositionTarget = t;\n" +
    control + "}\n" + body[tail:])
shutil.copyfile(source / "licenses.md", dest / "licenses.md")
