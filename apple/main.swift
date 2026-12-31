// Runs in a temporary macOS app or iOS Simulator app with a unique bundle ID.
import Foundation
import WebKit
import CryptoKit
#if os(iOS)
import UIKit
#else
import AppKit
#endif

@MainActor final class Fixture: NSObject, WKURLSchemeHandler, WKScriptMessageHandler, WKNavigationDelegate {
    private var events: [String] = []
    private let mode = CommandLine.arguments[1]
    private let assets = Bundle.main.resourceURL!
    private var reportURL: URL {
        #if os(iOS)
        let dir = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        #else
        let dir = Bundle.main.bundleURL.deletingLastPathComponent()
        #endif
        return dir.appendingPathComponent("events-\(CommandLine.arguments[2]).json")
    }

    func mark(_ event: String) {
        guard events.count < 32, event.range(of: "^[a-z0-9-]{1,128}$", options: .regularExpression) != nil else {
            fatalError("Unexpected fixture message")
        }
        events.append(event)
        let report: [String: Any] = ["pid": ProcessInfo.processInfo.processIdentifier,
                                     "mode": mode, "events": events]
        try! JSONSerialization.data(withJSONObject: report).write(to: reportURL, options: .atomic)
    }

    func makeView() -> WKWebView {
        #if os(iOS)
        mark(UIDevice.current.userInterfaceIdiom == .pad ? "ipad" : "iphone")
        #else
        mark("macos")
        #endif
        let config = WKWebViewConfiguration()
        config.setURLSchemeHandler(self, forURLScheme: "tauri")
        let controls = config.userContentController
        controls.add(self, name: "checkpoint")
        controls.add(self, name: "digest")
        controls.add(self, name: "focusEditor")
        let driver = try! String(contentsOf: assets.appendingPathComponent("driver.js"), encoding: .utf8)
        controls.addUserScript(WKUserScript(source: "const retryQuota = \(mode == "retry");\n" + driver,
                                           injectionTime: .atDocumentStart, forMainFrameOnly: true))
        let view = WKWebView(frame: .zero, configuration: config)
        view.navigationDelegate = self
        return view
    }

    func open(_ view: WKWebView) {
        let fragment = mode == "retry" ? "quota" : mode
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

    #if os(iOS)
    private func activeEditor(_ view: UIView) -> UIView? {
        if view.isFirstResponder { return view }
        for child in view.subviews {
            if let active = activeEditor(child) { return active }
        }
        return nil
    }

    // WebKit's selection notification to UIKit may follow the JS checkpoint.
    // Poll eligibility, but dispatch at most once to the focused WebView.
    private func sendWhenReady(_ action: Selector, in view: WKWebView, remaining: Int) {
        let active = activeEditor(view)
        let target = active?.target(forAction: action, withSender: nil) as? UIView
        if view.window?.isKeyWindow == true, let target = target,
           target === view || target.isDescendant(of: view) {
            if !UIApplication.shared.sendAction(action, to: target, from: nil, for: nil) {
                mark("failed-action")
            }
            return
        }
        guard remaining > 0 else {
            mark(view.window?.isKeyWindow != true ? "failed-window" :
                 active == nil ? "failed-responder" : "failed-edit-target")
            return
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.1) {
            self.sendWhenReady(action, in: view, remaining: remaining - 1)
        }
    }
    #endif

    // Act only on this temporary app's focused WebKit input. Wait for
    // responder registration, but never repeat an input after dispatch.
    private func compose(_ step: String, in view: WKWebView, attempts: Int = 50) {
        guard ["begin-mark", "replace-mark", "commit-mark", "cancel-mark", "append-emoji"].contains(step) else { return }
        let text = step == "cancel-mark" ? "" : (step == "begin-mark" ? "zh" : "中文")
        let selection = NSRange(location: text.utf16.count, length: 0)
        if view.window?.isKeyWindow == true {
            #if os(iOS)
            if let client = activeEditor(view) as? UITextInput {
                switch step {
                case "append-emoji": client.insertText("📝")
                case "commit-mark": client.unmarkText()
                default: client.setMarkedText(text, selectedRange: selection)
                }
                return
            }
            #else
            if let focused = view.window?.firstResponder as? NSView,
               focused === view || focused.isDescendant(of: view),
               let client = focused as? NSTextInputClient {
                let current = NSRange(location: NSNotFound, length: 0)
                switch step {
                case "append-emoji": client.insertText("📝", replacementRange: current)
                case "commit-mark": client.unmarkText()
                default: client.setMarkedText(text, selectedRange: selection, replacementRange: current)
                }
                return
            }
            #endif
        }
        if attempts == 0 { mark("failed-input-client"); return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.1) {
            self.compose(step, in: view, attempts: attempts - 1)
        }
    }

    // Never target a different window or synthesize system-wide keys.
    private func clipboard(_ step: String, in view: WKWebView) {
        guard step == "saved-1" || step == "redone" else { return }
        let action = NSSelectorFromString(step == "saved-1" ? "cut:" : "paste:")
        #if os(iOS)
        sendWhenReady(action, in: view, remaining: 60)
        #else
        let sent = view.window?.isKeyWindow == true &&
            NSApp.sendAction(action, to: nil, from: view)
        if !sent { mark("failed-action-" + step) }
        #endif
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, let text = message.body as? String else {
            mark("failed-message")
            return
        }
        if message.name == "focusEditor" {
            // Match a host-triggered editing gesture on mobile WebKit. The page
            // still requires real DOM focus and checks every post-edit byte.
            guard let view = message.webView, text == "focus" else {
                mark("failed-focus-request")
                return
            }
            if mode.hasPrefix("hidden-") {
                view.evaluateJavaScript("window.hiddenHistory()") { result, error in
                    self.mark(error == nil ? (result as? String ?? "failed-result") : "failed-history")
                }
                return
            }
            view.evaluateJavaScript("""
                (() => {
                    const field = document.querySelector('textarea, .cm-content');
                    if (!field) return false;
                    field.focus();
                    return document.activeElement === field;
                })()
                """) { result, error in
                if error != nil || result as? Bool != true { self.mark("failed-editor-focus") }
            }
        } else if message.name == "digest" {
            // Custom origins don't reliably expose SubtleCrypto. Hash only the
            // synthetic test note in this process, without logging its content.
            let body = Data(text.utf8)
            let sha = SHA256.hash(data: body).map { String(format: "%02x", $0) }.joined()
            mark("recovered-\(body.count)-\(sha)")
        } else {
            mark(text)
            if mode == "marked" || mode == "cancelmarked", let view = message.webView { compose(text, in: view) }
            if mode == "clipboard", let view = message.webView {
                clipboard(text, in: view)
            }
        }
    }
}

#if os(iOS)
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
        return true
    }

    private var launched = false
    func applicationDidBecomeActive(_ application: UIApplication) {
        guard !launched, let view = window?.rootViewController?.view as? WKWebView else { return }
        launched = true
        view.becomeFirstResponder()
        fixture.open(view)
    }
}
UIApplicationMain(CommandLine.argc, CommandLine.unsafeArgv, nil, NSStringFromClass(Delegate.self))
#else
// The AppKit entry point runs on the main thread. Swift 5 mode does not
// infer main-actor isolation for top-level declarations.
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
#endif
