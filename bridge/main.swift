import Foundation
import AppKit
import WebKit

@MainActor final class Fixture: NSObject, WKURLSchemeHandler, WKScriptMessageHandler, WKNavigationDelegate {
    private let assets = Bundle.main.resourceURL!
    private let dir = URL(fileURLWithPath: CommandLine.arguments[1])
    private let mode = CommandLine.arguments[2]

    func mark(_ event: String) {
        print(event)
        exit(1)
    }
    func makeView() -> WKWebView {
        let config = WKWebViewConfiguration()
        config.setURLSchemeHandler(self, forURLScheme: "tauri")
        let controls = config.userContentController
        controls.add(self, name: "checkpoint")
        let view = WKWebView(frame: .zero, configuration: config)
        view.navigationDelegate = self
        return view
    }

    func open(_ view: WKWebView) {

        let encoded = try! Data(contentsOf: dir.appendingPathComponent("input")).base64EncodedString()
        let fragment = mode + ":" + encoded
        print("WKWebView", Bundle(for: WKWebView.self).infoDictionary?["CFBundleVersion"] ?? "?")
        view.load(URLRequest(url: URL(string: "tauri://localhost/index.html#\(fragment)")!))
    }

    func webView(_ webView: WKWebView, start task: WKURLSchemeTask) {
        guard let url = task.request.url, url.host == "localhost",
              ["/index.html", "/probe.js", "/editor.js"].contains(url.path),
              let body = try? Data(contentsOf: assets.appendingPathComponent(url.lastPathComponent)) else {
            task.didFailWithError(URLError(.resourceUnavailable))
            return
        }
        let mime = url.pathExtension == "js" ? "text/javascript" : "text/html"
        let response = HTTPURLResponse(url: url, statusCode: 200, httpVersion: nil, headerFields: [
            "Content-Type": mime + "; charset=utf-8", "Access-Control-Allow-Origin": "*",
            "Content-Security-Policy": "default-src 'none'; script-src tauri:; style-src 'unsafe-inline'"
        ])!
        task.didReceive(response)
        task.didReceive(body)
        task.didFinish()
    }

    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) {}
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { mark("failed-web-process") }
    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        mark("failed-navigation")
    }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
                 withError error: Error) { mark("failed-provisional") }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, let text = message.body as? String else {
            mark("failed-message")
            return
        }

        guard text.hasPrefix("ok:") else { mark(text); return }
        try! Data(text.dropFirst(3).utf8).write(to: dir.appendingPathComponent(mode), options: .atomic)
        exit(0)
    }
}

MainActor.assumeIsolated {
    let app = NSApplication.shared
    app.setActivationPolicy(.regular)
    let fixture = Fixture()
    let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 840, height: 640),
                          styleMask: [.titled, .closable], backing: .buffered, defer: false)
    let view = fixture.makeView()
    window.contentView = view
    window.makeKeyAndOrderFront(nil)
    window.makeFirstResponder(view)
    app.activate(ignoringOtherApps: true)
    fixture.open(view)
    app.run()
}
