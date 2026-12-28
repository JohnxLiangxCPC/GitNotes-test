import SwiftUI
import UniformTypeIdentifiers
import UIKit

@main
struct PickerCheck: App {
    var body: some Scene {
        WindowGroup { Screen() }
    }
}

struct Screen: UIViewControllerRepresentable {
    func makeUIViewController(context: Context) -> Importer { Importer() }
    func updateUIViewController(_ controller: Importer, context: Context) {}
}

final class Importer: UIViewController, UIDocumentPickerDelegate {
    private let result = UILabel()

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .systemBackground
        result.text = "Ready"
        result.accessibilityIdentifier = "result"
        let button = UIButton(type: .system)
        button.setTitle("Import", for: .normal)
        button.addTarget(self, action: #selector(choose), for: .touchUpInside)
        let save = UIButton(type: .system)
        save.setTitle("Export", for: .normal)
        save.addTarget(self, action: #selector(exportCopy), for: .touchUpInside)
        let stack = UIStackView(arrangedSubviews: [result, button, save])
        stack.spacing = 18
        stack.axis = .vertical
        stack.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            stack.centerYAnchor.constraint(equalTo: view.centerYAnchor)
        ])
    }

    @objc private func exportCopy() {
        result.text = "Preparing"
        let attempt = SaveAttempt(host: self)
        DispatchQueue.global(qos: .userInitiated).async {
            let code = attempt.run()
            DispatchQueue.main.async { self.result.text = "Exported \(code)" }
        }
    }

    @objc private func choose() {
        let filters = ["text/markdown", "text/plain", "md", "markdown", "txt"]
        let types = filters.compactMap { UTType(mimeType: $0) ?? UTType(filenameExtension: $0) }
        let picker = UIDocumentPickerViewController(forOpeningContentTypes: types, asCopy: true)
        picker.modalPresentationStyle = .fullScreen
        picker.delegate = self
        picker.allowsMultipleSelection = false
        present(picker, animated: true)
    }

    func documentPickerWasCancelled(_ controller: UIDocumentPickerViewController) {
        result.text = "Cancelled"
    }

    func documentPicker(_ controller: UIDocumentPickerViewController, didPickDocumentsAt urls: [URL]) {
        guard urls.count == 1, let file = urls.first, file.isFileURL else {
            result.text = "Unexpected selection"
            return
        }
        let docs = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        let components = file.pathComponents
        let kind = components.contains("tmp") ? "tmp" : (components.contains("Inbox") ? "Inbox" : "other")
        let code = file.path.withCString { f in docs.path.withCString { d in check_import(f, d) } }
        result.text = "Read \(code) \(kind)"
    }
}

// Rust waits on a worker while UIKit owns the picker on the main thread.
private final class SaveAttempt: NSObject, UIDocumentPickerDelegate {
    private let host: UIViewController
    private let docs = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
    private let finished = DispatchSemaphore(value: 0)
    private var destination: String? = ""

    init(host: UIViewController) {
        self.host = host
        super.init()
    }

    func run() -> Int32 {
        withExtendedLifetime(self) {
            docs.path.withCString { path in
                check_export(path, Unmanaged.passUnretained(self).toOpaque()) { raw, name in
                    let request = Unmanaged<SaveAttempt>.fromOpaque(raw!).takeUnretainedValue()
                    let file = request.docs.appendingPathComponent(String(cString: name!))
                    guard FileManager.default.fileExists(atPath: file.path) else { return strdup("") }
                    DispatchQueue.main.async {
                        let picker = UIDocumentPickerViewController(url: file, in: .exportToService)
                        picker.delegate = request
                        picker.modalPresentationStyle = .fullScreen
                        request.host.present(picker, animated: true)
                    }
                    guard request.finished.wait(timeout: .now() + 180) == .success else { return strdup("") }
                    guard let selected = request.destination else { return nil }
                    return selected.withCString { strdup($0) }
                }
            }
        }
    }

    func documentPickerWasCancelled(_ controller: UIDocumentPickerViewController) {
        destination = nil
        finished.signal()
    }

    func documentPicker(_ controller: UIDocumentPickerViewController, didPickDocumentsAt urls: [URL]) {
        if urls.count == 1, let url = urls.first, url.isFileURL { destination = url.path }
        finished.signal()
    }
}
