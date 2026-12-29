import Foundation
import UIKit
import WebKit

@MainActor final class Fixture: NSObject, WKURLSchemeHandler, WKScriptMessageHandler, WKNavigationDelegate {
    private let assets = Bundle.main.resourceURL!
    private let dir = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
    private let mode = CommandLine.arguments[1]
    private var phase: Int32 { ["save": 1, "draft": 3, "rescue": 5][mode]! }
    func runNative(_ step: Int32) {
        dir.path.withCString { mobile_exercise($0, step) }
    }

    func mark(_ event: String) {
        try! Data(event.utf8).write(to: dir.appendingPathComponent("failure"), options: .atomic)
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

        runNative(phase)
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
        try! Data(text.dropFirst(3).utf8).write(to: dir.appendingPathComponent("reply"), options: .atomic)
        runNative(phase + 1)
        let receipt = [
            "pid": String(ProcessInfo.processInfo.processIdentifier),
            "device": UIDevice.current.userInterfaceIdiom == .pad ? "ipad" : "iphone",
            "webkit": Bundle(for: WKWebView.self).infoDictionary?["CFBundleVersion"] as? String ?? "?",
            "os": UIDevice.current.systemVersion,
            "mode": mode
        ]
        try! JSONSerialization.data(withJSONObject: receipt)
            .write(to: dir.appendingPathComponent(mode), options: .atomic)
    }
}

final class Delegate: UIResponder, UIApplicationDelegate {
    var window: UIWindow?
    let fixture = Fixture()
    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions options: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        let win = UIWindow(frame: UIScreen.main.bounds)
        let root = UIViewController()
        let view = fixture.makeView()
        root.view = view
        win.rootViewController = root
        window = win
        win.makeKeyAndVisible()
        fixture.open(view)
        return true
    }
}
UIApplicationMain(CommandLine.argc, CommandLine.unsafeArgv, nil, NSStringFromClass(Delegate.self))
