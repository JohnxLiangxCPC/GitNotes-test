import XCTest

final class PickerTests: XCTestCase {
    let app = XCUIApplication()

    private func element(_ pattern: String, timeout: TimeInterval = 2) -> XCUIElement? {
        let predicate = NSPredicate(format: "label MATCHES[c] %@", pattern)
        let item = app.descendants(matching: .any).matching(predicate).firstMatch
        return item.waitForExistence(timeout: timeout) && item.isHittable ? item : nil
    }

    private func dumpPicker() {
        // The simulator is new and contains only the disposable fixture.
        let lines = app.debugDescription.split(separator: "\n")
        for line in lines.filter({ !$0.contains("Other,") }).prefix(70) {
            print("PICKER_TREE \(line.prefix(200))")
        }
    }

    private func chooseNote() {
        for step in 0..<6 {
            if let file = element("PickerSeed.*", timeout: step == 0 ? 5 : 2) {
                file.tap()
                if let open = element("Open", timeout: 2) {
                    open.tap()
                }
                return
            }
            if let folder = element("NoteSource.*") {
                folder.tap()
            } else if element("On My (iPhone|iPad)") != nil && app.navigationBars.staticTexts
                .matching(NSPredicate(format: "label BEGINSWITH 'On My '")).count > 0 {
                // We are already in local storage. Wait for the file provider.
                continue
            } else if let local = element("On My (iPhone|iPad)") {
                local.tap()
            } else if let browse = element("Browse|Locations|Show Sidebar|Sidebar") {
                browse.tap()
            } else {
                break
            }
        }
        dumpPicker()
        XCTFail("Could not select the synthetic note")
    }

    func testImport() {
        continueAfterFailure = false
        // Initialize the shared fixture even if Xcode has cloned the simulator.
        let source = XCUIApplication(bundleIdentifier: "org.example.NoteSource")
        source.launch()
        XCTAssertTrue(source.staticTexts["Disposable note source"].waitForExistence(timeout: 30))
        app.launchArguments = ["-AppleLanguages", "(en)", "-AppleLocale", "en_US"]
        app.launch()
        let button = app.buttons["Import"]
        XCTAssertTrue(button.waitForExistence(timeout: 30))
        button.tap()
        chooseNote()
        let status = app.staticTexts["result"]
        XCTAssertTrue(status.waitForExistence(timeout: 20))
        print("PICKER_RESULT \(status.label)")
        XCTAssertTrue(["Read 0 tmp", "Read 0 Inbox"].contains(status.label))
    }
}
