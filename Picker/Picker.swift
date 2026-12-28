import SwiftUI
import UniformTypeIdentifiers
import UIKit

@main
struct PickerCheck: App {
    var body: some Scene {
        WindowGroup { Screen() }
    }
}

struct Screen: View {
    @State private var showing = false
    @State private var result = "Ready"

    var body: some View {
        VStack {
            Text(result).accessibilityIdentifier("result")
            Button("Import") { showing = true }
        }.fullScreenCover(isPresented: $showing) {
            Importer { message in
                result = message
                showing = false
            }
        }
    }
}

struct Importer: UIViewControllerRepresentable {
    let done: (String) -> Void

    func makeCoordinator() -> Delegate { Delegate(done) }

    func makeUIViewController(context: Context) -> UIDocumentPickerViewController {
        let filters = ["text/markdown", "text/plain", "md", "markdown", "txt"]
        let types = filters.compactMap { UTType(mimeType: $0) ?? UTType(filenameExtension: $0) }
        let picker = UIDocumentPickerViewController(forOpeningContentTypes: types, asCopy: true)
        picker.delegate = context.coordinator
        return picker
    }

    func updateUIViewController(_ picker: UIDocumentPickerViewController, context: Context) {}

    final class Delegate: NSObject, UIDocumentPickerDelegate {
        let done: (String) -> Void
        init(_ done: @escaping (String) -> Void) { self.done = done }

        func documentPickerWasCancelled(_ picker: UIDocumentPickerViewController) {
            done("Cancelled")
        }

        func documentPicker(_ picker: UIDocumentPickerViewController, didPickDocumentsAt urls: [URL]) {
            guard urls.count == 1, let file = urls.first, file.isFileURL else {
                done("Unexpected selection")
                return
            }
            let docs = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
            let components = file.pathComponents
            let kind = components.contains("tmp") ? "tmp" : (components.contains("Inbox") ? "Inbox" : "other")
            let code = file.path.withCString { f in docs.path.withCString { d in check_import(f, d) } }
            done("Read \(code) \(kind)")
        }
    }
}
