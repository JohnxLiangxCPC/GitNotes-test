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
            if seed {
                state = actual == data ? "Note created" : "Seed mismatch"
            } else {
                let copies = try fm.contentsOfDirectory(at: root, includingPropertiesForKeys: nil)
                    .filter { $0.lastPathComponent.hasPrefix("Picker-") && $0.pathExtension == "md" }
                let edited = data + Data("加寫一行 / ok\r\n".utf8)
                if copies.count == 1 {
                    let copy = try Data(contentsOf: copies[0])
                    state = actual == data && copy == edited ? "Both intact" : "Content changed"
                } else {
                    state = "Unexpected export count"
                }
            }
        } catch {
            state = seed ? "Cannot create fixture" : "Cannot read original"
        }
    }

    var body: some Scene {
        WindowGroup { Text(state) }
    }
}
