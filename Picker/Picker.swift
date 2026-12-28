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
        let stack = UIStackView(arrangedSubviews: [result, button])
        stack.axis = .vertical
        stack.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            stack.centerYAnchor.constraint(equalTo: view.centerYAnchor)
        ])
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
