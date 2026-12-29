import UIKit
import SwiftUI

@main
struct NoteSource: App {
    var body: some Scene {
        WindowGroup { Screen() }
    }
}

struct Screen: UIViewControllerRepresentable {
    func makeUIViewController(context: Context) -> Sender { Sender() }
    func updateUIViewController(_ controller: Sender, context: Context) {}
}

final class Sender: UIViewController {
    private var sheet: UIDocumentInteractionController?
    private let names = ["中文 #1.md", "筆記 #2.markdown"]
    private let texts = ["\u{feff}# 中文 📝  \r\n第二行\r\n", "# 筆記2\n\n🚲\n"]
    private let root = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .systemBackground
        let stack = UIStackView()
        stack.axis = .vertical
        stack.spacing = 40
        stack.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            stack.centerYAnchor.constraint(equalTo: view.centerYAnchor)
        ])
        for (idx, name) in names.enumerated() {
            let note = root.appendingPathComponent(name)
            let data = Data(texts[idx].utf8)
            if ProcessInfo.processInfo.arguments.contains("--seed") {
                try! data.write(to: note, options: .withoutOverwriting)
            }
            precondition(try! Data(contentsOf: note) == data)
            let button = UIButton(type: .system)
            button.tag = idx
            button.setTitle("Send \(idx)", for: .normal)
            button.addTarget(self, action: #selector(send(_:)), for: .touchUpInside)
            stack.addArrangedSubview(button)
        }
    }

    @objc private func send(_ button: UIButton) {
        let interaction = UIDocumentInteractionController(url: root.appendingPathComponent(names[button.tag]))
        interaction.uti = "net.daringfireball.markdown"
        sheet = interaction
        if !interaction.presentOpenInMenu(from: button.bounds, in: button, animated: true) {
            button.setTitle("No destination", for: .normal)
        }
    }
}
