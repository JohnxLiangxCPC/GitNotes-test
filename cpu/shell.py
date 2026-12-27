"""Confirm a local JavaScript callback on a fresh API 35 AOSP virtual device."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import secrets
import subprocess
import time


def adb(*args):
    return subprocess.check_output(["adb", "-s", "emulator-5580", *args],
                                   text=True, timeout=30).strip()


token = "/" + secrets.token_hex(16)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != token:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b'<script>fetch(location.pathname+"/ok",{method:"POST"})</script>')
        self.server.served = True

    def do_POST(self):
        if self.path != token + "/ok" or not self.server.served:
            return self.send_error(404)
        self.send_response(204)
        self.end_headers()
        self.server.callback = True


with HTTPServer(("127.0.0.1", 0), Handler) as server:
    server.served = server.callback = False
    server.timeout = 2
    port = adb("reverse", "tcp:0", "tcp:" + str(server.server_port))
    if not port.isdigit() or int(port) < 1:
        raise ValueError("No reverse port")
    try:
        print(adb("shell", "am", "start", "-a", "android.intent.action.VIEW",
                  "-d", f"http://127.0.0.1:{port}{token}",
                  "-n", "org.chromium.webview_shell/.WebViewBrowserActivity"))
        deadline = time.monotonic() + 60
        while not server.callback and time.monotonic() < deadline:
            server.handle_request()
        if not server.callback:
            raise RuntimeError(f"No JavaScript response, served={server.served}")
        print("WebView Shell JavaScript PASS")
    finally:
        adb("reverse", "--remove", "tcp:" + port)
