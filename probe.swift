import AppKit
import UniformTypeIdentifiers

// Serve as both a command line shell query and a minimal document recipient.
func inspect(_ path: String, _ bundle: String) throws {
    let url = URL(fileURLWithPath: path)
    let expected = URL(fileURLWithPath: bundle).resolvingSymlinksInPath().path
    let ws = NSWorkspace.shared
    let apps = ws.urlsForApplications(toOpen: url).map { $0.resolvingSymlinksInPath().path }
    let type = try url.resourceValues(forKeys: [.contentTypeKey]).contentType
    let owner = ws.urlForApplication(toOpen: url)?.resolvingSymlinksInPath().path
    let result: [String: Any] = ["type": type?.identifier ?? "", "plain": type?.conforms(to: .plainText) ?? false,
        "listed": apps.contains(expected), "default": owner ?? ""]
    FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: result))
}

class Delegate: NSObject, NSApplicationDelegate {
    var count = 0
    func application(_ application: NSApplication, open urls: [URL]) {
        let directory = Bundle.main.bundleURL.deletingLastPathComponent()
        let payload: [String: Any] = ["pid": ProcessInfo.processInfo.processIdentifier,
                                      "urls": urls.map { $0.path }]
        count += 1
        let output = directory.appendingPathComponent("receipt-\(count).json")
        try! JSONSerialization.data(withJSONObject: payload).write(to: output, options: .atomic)
        if count == 2 { DispatchQueue.main.async { application.terminate(nil) } }
    }
}

if CommandLine.arguments.count == 4 && CommandLine.arguments[1] == "inspect" {
    try inspect(CommandLine.arguments[2], CommandLine.arguments[3])
} else {
    let app = NSApplication.shared
    let delegate = Delegate()
    app.delegate = delegate
    DispatchQueue.main.asyncAfter(deadline: .now() + 75) { app.terminate(nil) }
    withExtendedLifetime(delegate) { app.run() }
}
