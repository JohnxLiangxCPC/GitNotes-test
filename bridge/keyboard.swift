import Foundation
import UIKit
import WebKit

@MainActor final class Fixture: NSObject, WKURLSchemeHandler, WKScriptMessageHandler, WKNavigationDelegate {
    private let assets = Bundle.main.resourceURL!
    private let dir = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
    private let mode = CommandLine.arguments.dropFirst().first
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

    private var frameHeight: CGFloat = 0
    private var before = 0.0
    private var nextStep = 1

    @objc private func shown(_ notification: Notification) {
        if let rect = notification.userInfo?[UIResponder.keyboardFrameEndUserInfoKey] as? CGRect {
            frameHeight = UIScreen.main.bounds.intersection(rect).height
        }
    }

    private var keyboardPolls = 0
    private var backgrounded = false
    private weak var editor: WKWebView?
    @objc private func hidden(_ notification: Notification) {
        frameHeight = 0
    }
    @objc private func enteredBackground(_ notification: Notification) {
        guard mode == "edit", nextStep == 4 else { return }
        backgrounded = true
        save("background", String(ProcessInfo.processInfo.processIdentifier))
    }
    @objc private func becameActive(_ notification: Notification) {
        guard backgrounded, let view = editor else { return }
        backgrounded = false
        save("active", String(ProcessInfo.processInfo.processIdentifier))
        evaluate(view, "void window.checkResume()")
    }
    func waitForKeyboard(_ view: WKWebView, step: Int) {
        guard nextStep == step else { return }
        // A cold simulator can resize the viewport before UIKit posts didShow.
        // Measure once after notification or record a failed sample at timeout.
        if frameHeight >= 130 || keyboardPolls >= 80 {
            evaluate(view, "window.measure(\(step))", delay: 0.6)
            return
        }
        keyboardPolls += 1
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) {
            self.waitForKeyboard(view, step: step)
        }
    }

    func open(_ view: WKWebView) {
        guard let mode = mode, mode == "edit" || mode == "reopen" else {
            mark("Unexpected cold launch")
            return
        }
        editor = view
        NotificationCenter.default.addObserver(self, selector: #selector(enteredBackground),
            name: UIApplication.didEnterBackgroundNotification, object: nil)
        NotificationCenter.default.addObserver(self, selector: #selector(becameActive),
            name: UIApplication.didBecomeActiveNotification, object: nil)
        NotificationCenter.default.addObserver(self, selector: #selector(hidden),
            name: UIResponder.keyboardDidHideNotification, object: nil)
        NotificationCenter.default.addObserver(self, selector: #selector(shown),
            name: UIResponder.keyboardDidShowNotification, object: nil)
        view.load(URLRequest(url: URL(string: "tauri://localhost/index.html#keyboard-\(mode)")!))
    }

    func evaluate(_ view: WKWebView, _ action: String, delay: Double = 0.8) {
        DispatchQueue.main.asyncAfter(deadline: .now() + delay) {
            view.evaluateJavaScript(action) { _, error in
                if error != nil { self.mark("script error") }
            }
        }
    }

    func responder(_ view: UIView) -> UIKeyInput? {
        if view.isFirstResponder, let field = view as? UIKeyInput { return field }
        for child in view.subviews {
            if let match = responder(child) { return match }
        }
        return nil
    }

    func save(_ name: String, _ value: String) {
        try! Data(value.utf8).write(to: dir.appendingPathComponent(name), options: .atomic)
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

        guard let view = message.webView else { mark("missing view"); return }
        switch text {
        case "event:ready":
            evaluate(view, "window.measure(1)")
        case "event:typed":
            evaluate(view, "window.measure(3)")
        case "event:resumed":
            keyboardPolls = 0
            evaluate(view, "window.focusNote()", delay: 0.1)
            waitForKeyboard(view, step: 4)
        case "event:updated":
            evaluate(view, "window.measure(5)")
        case "event:recovered":
            save("reopen", String(ProcessInfo.processInfo.processIdentifier))
        default:
            guard text.hasPrefix("metrics:") else { mark(text); return }
            let bytes = Data(text.dropFirst(8).utf8)
            guard var data = try? JSONSerialization.jsonObject(with: bytes) as? [String: Any],
                  let h = data["visualHeight"] as? Double,
                  let step = data["step"] as? Int, step == nextStep else {
                mark("metrics parse"); return
            }
            data["keyboard"] = Double(frameHeight)
            data["polls"] = keyboardPolls
            data["guide"] = Double(view.superview?.keyboardLayoutGuide.layoutFrame.height ?? 0)
            data["pid"] = Int(ProcessInfo.processInfo.processIdentifier)
            data["device"] = UIDevice.current.userInterfaceIdiom == .pad ? "ipad" : "iphone"
            data["system"] = UIDevice.current.systemVersion
            data["webKit"] = Bundle(for: WKWebView.self).infoDictionary?["CFBundleVersion"] as? String ?? "?"
            try! JSONSerialization.data(withJSONObject: data)
                .write(to: dir.appendingPathComponent("step\(step)"), options: .atomic)
            guard data["visible"] as? Bool == true, data["correct"] as? Bool == true else {
                mark("unexpected caret or text"); return
            }
            nextStep += 1
            if step == 1 {
                before = h
                evaluate(view, "window.focusNote()", delay: 0.1)
                waitForKeyboard(view, step: 2)
            } else if frameHeight < 130 || before - h < 110 || data["focus"] as? Bool != true {
                mark("no visible keyboard")
            } else if step == 2 || step == 4 {
                guard let input = responder(view) else { mark("missing text input"); return }
                input.insertText(step == 2 ? "x" : "y")
            } else if step == 3 {
                save("beforeSwitch", String(ProcessInfo.processInfo.processIdentifier))
            } else if step == 5 {
                save("edit", String(ProcessInfo.processInfo.processIdentifier))
            }
        }
    }
}

final class Delegate: UIResponder, UIApplicationDelegate {
    var window: UIWindow?
    let fixture = Fixture()
    func application(_ application: UIApplication, open url: URL,
                     options: [UIApplication.OpenURLOptionsKey: Any] = [:]) -> Bool {
        guard let identifier = Bundle.main.bundleIdentifier,
              url.absoluteString == identifier + "://resume" else { return false }
        fixture.save("link", String(ProcessInfo.processInfo.processIdentifier))
        return true
    }
    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions options: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        let win = UIWindow(frame: UIScreen.main.bounds)
        let root = UIViewController()
        let view = fixture.makeView()
        root.view.addSubview(view)
        view.translatesAutoresizingMaskIntoConstraints = false
        let edges = root.view.safeAreaLayoutGuide
        NSLayoutConstraint.activate([
            view.topAnchor.constraint(equalTo: edges.topAnchor),
            view.bottomAnchor.constraint(equalTo: edges.bottomAnchor),
            view.leadingAnchor.constraint(equalTo: edges.leadingAnchor),
            view.trailingAnchor.constraint(equalTo: edges.trailingAnchor)
        ])
        win.rootViewController = root
        window = win
        win.makeKeyAndVisible()
        fixture.open(view)
        return true
    }
}
UIApplicationMain(CommandLine.argc, CommandLine.unsafeArgv, nil, NSStringFromClass(Delegate.self))
