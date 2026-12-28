import SwiftUI

@main
struct NoteSource: App {
    private let state: String

    init() {
        let fm = FileManager.default
        let root = fm.urls(for: .documentDirectory, in: .userDomainMask)[0]
        let note = root.appendingPathComponent("PickerSeed.md")
        let data = Data("\u{feff}# 中文 📝  \r\n第二行\r\n".utf8)
        let seed = ProcessInfo.processInfo.arguments.contains("--seed")
        do {
            if seed {
                try data.write(to: note, options: .withoutOverwriting)
            }
            let actual = try Data(contentsOf: note)
            state = actual == data ? (seed ? "Note created" : "Source intact") : "Content changed"
        } catch {
            state = seed ? "Cannot create fixture" : "Cannot read original"
        }
    }

    var body: some Scene {
        WindowGroup { Text(state) }
    }
}
