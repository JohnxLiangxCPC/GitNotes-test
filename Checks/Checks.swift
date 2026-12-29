import XCTest

final class OpenTests: XCTestCase {
    func testOpen() {
        continueAfterFailure = false
        let source = XCUIApplication()
        let receiver = XCUIApplication(bundleIdentifier: "org.example.Picker")
        XCTAssertEqual(receiver.state, .notRunning)
        source.launchArguments = ["--seed"]
        source.launch()
        for index in 0..<2 {
            let target = NSPredicate(format: "label CONTAINS[c] 'InboxProbe' OR label CONTAINS[c] 'Picker'")
            func destination() -> XCUIElement? {
                let button = source.buttons["Send \(index)"]
                XCTAssertTrue(button.waitForExistence(timeout: 35))
                button.tap()
                let item = source.staticTexts.matching(target).firstMatch
                if item.waitForExistence(timeout: 15) && item.isHittable { return item }
                let more = source.staticTexts["More"].firstMatch
                if more.waitForExistence(timeout: 5) && more.isHittable {
                    print("MORE \(index)")
                    more.tap()
                    if item.waitForExistence(timeout: 12) && item.isHittable { return item }
                }
                for line in source.debugDescription.split(separator: "\n").filter({ $0.contains("label:") }).prefix(35) {
                    print("SHEET \(line.prefix(160))")
                }
                return nil
            }
            var candidate = destination()
            if candidate == nil {
                print("SHARE_SHEET \(index)")
                source.terminate()
                source.launchArguments = ["--share"]
                source.launch()
                candidate = destination()
            }
            guard let item = candidate else {
                XCTFail("Missing receiver in both system menus")
                return
            }
            print("SENDING \(index)")
            item.tap()
            XCTAssertTrue(receiver.wait(for: .runningForeground, timeout: 45))
            sleep(3)
            print("FOREGROUND \(index)")
            if index == 0 {
                // Start a new sender presentation without touching the receiver.
                source.terminate()
                source.launchArguments = []
                source.launch()
                XCTAssertTrue(source.wait(for: .runningForeground, timeout: 15))
                print("BACKGROUND_STATE \(receiver.state.rawValue)")
            }
        }
        source.terminate()
        source.launchArguments = []
        source.launch()
        XCTAssertTrue(source.buttons["Send 1"].waitForExistence(timeout: 35))
        print("SOURCE_REOPENED")
    }
}
