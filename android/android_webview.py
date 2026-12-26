"""Check AOSP WebView and optional Git Notes draft recovery on an x86_64 emulator."""

import argparse
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import subprocess
from threading import Event, Thread

SHELL = "org.chromium.webview_shell"
SAMPLE = "# 暫存 📝\r\n第二行  \r\n"


def draft_module():
    return Path(__file__).with_name("drafts.js").read_bytes()


def recovery_pages(root):
    module = draft_module()
    common = f"""
        const id = "{root}/draft";
        const send = (path, body) => fetch("{root}/" + path, {{method: "POST", body}});
        const run = async () => {{
    """
    write = f"""
        await send("js");
        const db = await import("{root}/drafts.js");
        await db.writeDraft({{id, name: "test.md", timestamp: Date.now()}}, {json.dumps(SAMPLE)});
        await send("stored");
    """
    read = f"""
        const db = await import("{root}/drafts.js");
        const draft = (await db.listDrafts()).find(item => item.id === id);
        if (!draft || !draft.revision || draft.bodyCrc32 === undefined) throw Error();
        const text = await db.readDraft(draft);
        if (draft.bytes !== new Blob([text]).size || db.checksumMismatch(draft, text)) throw Error();
        await db.removeDraft(draft);
        await send("result", text);
    """

    def html(operation):
        return (f'<!doctype html><title>Draft test</title><script>{common}{operation}'
                '}; run().catch(() => send("error"));</script>').encode()

    return {root: html(write), root + "/read": html(read), root + "/drafts.js": module}


def probe(adb, timeout, *, recovery=False):
    if (adb("shell", "getprop", "ro.kernel.qemu") != "1"
            or "x86_64" not in adb("shell", "getprop", "ro.product.cpu.abilist").split(",")
            or adb("shell", "getprop", "sys.boot_completed") != "1"
            or adb("shell", "am", "get-current-user") != "0"):
        raise RuntimeError("Requires a booted primary-user x86_64 emulator")
    packages = adb("shell", "pm", "list", "packages", "-s", SHELL).splitlines()
    if "package:" + SHELL not in packages:
        raise RuntimeError("AOSP system WebView shell is unavailable")

    def require_stopped():
        if adb("shell", "pidof " + SHELL + "; echo status=$?") != "status=1":
            raise RuntimeError("Expected the AOSP WebView shell to be stopped")

    require_stopped()

    page = "/" + secrets.token_hex(16)
    callback = page + "/js"
    pages = recovery_pages(page) if recovery else {
        page: (f'<!doctype html><title>WebView test</title><p>Local test</p>'
               f'<script>fetch("{callback}", {{method:"POST"}})</script>').encode()}
    served, executed = Event(), Event()
    stored, restarting, reopened, recovered = Event(), Event(), Event(), Event()
    first_done, second_done = Event(), Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            # Do not serve the seeding page to a restored tab.
            if (self.path not in pages or
                    (restarting.is_set() and self.path == page) or
                    (self.path == page + "/read" and not restarting.is_set())):
                self.send_error(404)
                return
            data = pages[self.path]
            self.send_response(200)
            mime = "text/javascript" if self.path.endswith(".js") else "text/html"
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            if self.path == page:
                served.set()
            elif self.path == page + "/read":
                reopened.set()

        def do_POST(self):
            done = None
            if not served.is_set() or (restarting.is_set() and
                                       self.path in {page + "/stored", callback}):
                self.send_error(404)
                return
            if self.path == callback:
                executed.set()
                if not recovery:
                    done = first_done
            elif recovery and self.path == page + "/stored" and executed.is_set():
                stored.set()
                done = first_done
            elif recovery and self.path == page + "/result" and reopened.is_set():
                expected = SAMPLE.encode()
                if (self.headers.get("Content-Length") == str(len(expected))
                        and self.rfile.read(len(expected)) == expected):
                    recovered.set()
                done = second_done
            elif recovery and self.path == page + "/error":
                done = second_done if restarting.is_set() else first_done
            else:
                self.send_error(404)
                return
            self.send_response(204)
            self.end_headers()
            if done:
                done.set()

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        port = adb("reverse", "tcp:0", f"tcp:{server.server_port}")
        if not port.isascii() or not port.isdecimal() or not 0 < int(port) <= 65535:
            raise RuntimeError("No allocated ADB reverse port")
        try:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()

            def launch(path):
                url = f"http://127.0.0.1:{port}{path}"
                adb("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", url,
                    "-n", SHELL + "/.WebViewBrowserActivity")

            try:
                launch(page)
                if first_done.wait(timeout) and stored.is_set() and served.is_set():
                    adb("shell", "am", "force-stop", SHELL)
                    require_stopped()
                    restarting.set()
                    # Verify the previous URL is retired before restarting Android's browser.
                    client = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                    try:
                        client.request("GET", page)
                        reply = client.getresponse()
                        reply.read()
                        if reply.status != 404:
                            raise RuntimeError("Seed URL still available after force-stop")
                        print("Seed page returned 404 after force-stop", flush=True)
                    finally:
                        client.close()
                    launch(page + "/read")
                    second_done.wait(timeout)
            finally:
                server.shutdown()
                worker.join()
                adb("shell", "am", "force-stop", SHELL)
        finally:
            adb("reverse", "--remove", "tcp:" + port)
    report = {"test_target": "x86_64-emulator", "html_served": served.is_set(),
              "javascript_confirmed": served.is_set() and executed.is_set()}
    if recovery:
        report.update(draft_committed=stored.is_set(), restart_page_served=reopened.is_set(),
                      draft_recovered=recovered.is_set())
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--adb", default="adb")
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--recovery", action="store_true",
                        help="Check Git Notes IndexedDB recovery across WebView shell restarts")
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("Expected a positive timeout in seconds")

    def adb(*command):
        result = subprocess.run([args.adb, "-s", args.serial, *command],
                                text=True, capture_output=True, timeout=args.timeout)
        if result.returncode:
            raise RuntimeError(f"ADB {command[0]} failed")
        return result.stdout.strip()

    report = probe(adb, args.timeout, recovery=args.recovery)
    print(json.dumps(report))
    if not report["javascript_confirmed"] or (args.recovery and not report["draft_recovered"]):
        raise SystemExit(1)
