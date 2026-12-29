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
            let button = source.buttons["Send \(index)"]
            XCTAssertTrue(button.waitForExistence(timeout: 35))
            button.tap()
            let target = NSPredicate(format: "label CONTAINS[c] 'InboxProbe' OR label CONTAINS[c] 'Picker'")
            // SpringBoard also exposes a return-to-app breadcrumb with this label.
            let item = source.staticTexts.matching(target).firstMatch
            guard item.waitForExistence(timeout: 35) && item.isHittable else {
                for line in source.debugDescription.split(separator: "\n").filter({ !$0.contains("Other,") }).prefix(50) {
                    print("SHEET \(line.prefix(160))")
                }
                XCTFail("Missing receiver in Open In menu")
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
