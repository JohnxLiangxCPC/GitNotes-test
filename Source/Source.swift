import SwiftUI

@main
struct NoteSource: App {
    var body: some Scene {
        WindowGroup {
            Text("Disposable note source")
                .onAppear {
                    let root = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
                    let note = root.appendingPathComponent("PickerSeed.md")
                    let data = Data("\u{feff}# 中文 📝  \r\n第二行\r\n".utf8)
                    if !FileManager.default.fileExists(atPath: note.path) {
                        try! data.write(to: note, options: .withoutOverwriting)
                    }
                }
        }
    }
}
