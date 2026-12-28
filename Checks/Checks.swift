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
        for step in 0..<9 {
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
            } else if step < 3 {
                // On iPad the sidebar may be hidden in portrait.
                let edge = app.coordinate(withNormalizedOffset: CGVector(dx: 0.003, dy: 0.4))
                let middle = app.coordinate(withNormalizedOffset: CGVector(dx: 0.6, dy: 0.4))
                edge.press(forDuration: 0.05, thenDragTo: middle)
            } else if let search = element("Search"), step < 6 {
                search.tap()
                let field = app.searchFields.firstMatch
                if field.waitForExistence(timeout: 4) {
                    field.tap()
                    field.typeText("PickerSeed")
                }
            } else {
                break
            }
        }
        dumpPicker()
        XCTFail("Could not select the synthetic note")
    }

    private func saveInSource() {
        let save = app.buttons["Save"].firstMatch
        for _ in 0..<8 {
            let seed = app.descendants(matching: .any)
                .matching(NSPredicate(format: "label BEGINSWITH 'PickerSeed'")).firstMatch
            let title = app.navigationBars["NoteSource"].firstMatch
            if seed.waitForExistence(timeout: 3) || title.exists ||
                app.navigationBars.staticTexts["NoteSource"].exists {
                if save.waitForExistence(timeout: 5) && save.isEnabled && save.isHittable {
                    save.tap()
                    return
                }
            } else if let folder = element("NoteSource.*", timeout: 2) {
                folder.tap()
            } else if let local = element("On My (iPhone|iPad)") {
                local.tap()
            } else if let browse = element("Browse|Locations|Show Sidebar|Sidebar") {
                browse.tap()
            }
        }
        dumpPicker()
        XCTFail("No writable NoteSource location")
    }

    private func cancelExport() {
        let cancel = app.buttons["Cancel"].firstMatch
        let save = app.buttons["Save"].firstMatch
        guard save.waitForExistence(timeout: 30) else {
            dumpPicker()
            XCTFail("Missing save sheet")
            return
        }
        // In a nested folder the iPhone's leading item is a back button.
        // Go up to the location list before looking for Cancel again.
        for _ in 0..<4 {
            if cancel.waitForExistence(timeout: 2) && cancel.isHittable {
                cancel.tap()
                return
            }
            let back = app.navigationBars.buttons
                .matching(NSPredicate(format: "label MATCHES[c] 'On My iPhone|Browse|Locations|Back'"))
                .firstMatch
            guard back.exists && back.isHittable else { break }
            back.tap()
        }
        // Some compact save sheets have a grabber as their only dismissal.
        dumpPicker()
        let bar = app.navigationBars.firstMatch
        guard bar.exists else {
            XCTFail("Missing picker navigation bar")
            return
        }
        let top = bar.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.03))
        let bottom = app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.96))
        top.press(forDuration: 0.05, thenDragTo: bottom)
    }

    func testImportAndExport() {
        continueAfterFailure = false
        // Initialize the shared fixture even if Xcode has cloned the simulator.
        let source = XCUIApplication(bundleIdentifier: "org.example.NoteSource")
        source.launchArguments = ["--seed"]
        source.launch()
        XCTAssertTrue(source.staticTexts["Note created"].waitForExistence(timeout: 30))
        app.launchArguments = ["-AppleLanguages", "(en)", "-AppleLocale", "en_US"]
        app.launch()
        let button = app.buttons["Import"]
        XCTAssertTrue(button.waitForExistence(timeout: 30))
        button.tap()
        let cancel = app.buttons["Cancel"].firstMatch
        guard cancel.waitForExistence(timeout: 20) else {
            dumpPicker()
            XCTFail("Missing Cancel button")
            return
        }
        cancel.tap()
        let status = app.staticTexts["result"]
        expectation(for: NSPredicate(format: "label == 'Cancelled'"), evaluatedWith: status)
        waitForExpectations(timeout: 20)
        XCTAssertEqual(status.label, "Cancelled")
        print("CANCEL_VERIFIED")
        button.tap()
        chooseNote()
        let read = NSPredicate(format: "label BEGINSWITH 'Read '")
        expectation(for: read, evaluatedWith: status)
        waitForExpectations(timeout: 20)
        print("PICKER_RESULT \(status.label)")
        XCTAssertTrue(["Read 0 tmp", "Read 0 Inbox"].contains(status.label))

        let export = app.buttons["Export"]
        export.tap()
        cancelExport()
        let returned = NSPredicate(format: "label BEGINSWITH 'Exported '")
        expectation(for: returned, evaluatedWith: status)
        waitForExpectations(timeout: 30)
        XCTAssertEqual(status.label, "Exported 0")
        print("EXPORT_CANCEL_CLEAN")
        export.tap()
        XCTAssertTrue(app.buttons["Save"].firstMatch.waitForExistence(timeout: 30))
        saveInSource()
        expectation(for: returned, evaluatedWith: status)
        waitForExpectations(timeout: 45)
        print("EXPORT_RESULT \(status.label)")
        XCTAssertEqual(status.label, "Exported 1")
        print("EXPORT_HANDOFF_CLEAN")

        // A second process may only read, never recreate, the original.
        source.terminate()
        source.launchArguments = []
        source.launch()
        XCTAssertTrue(source.staticTexts["Both intact"].waitForExistence(timeout: 30))
        print("BOTH_REOPENED")
    }
}
