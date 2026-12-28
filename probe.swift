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

try inspect(CommandLine.arguments[2], CommandLine.arguments[3])
