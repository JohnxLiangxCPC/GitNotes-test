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
            func lookup(_ app: XCUIApplication, timeout: TimeInterval) -> XCUIElement? {
                let item = app.descendants(matching: .any).matching(target).firstMatch
                return item.waitForExistence(timeout: timeout) && item.isHittable ? item : nil
            }
            let board = XCUIApplication(bundleIdentifier: "com.apple.springboard")
            guard let item = lookup(source, timeout: 30) ?? lookup(board, timeout: 6) else {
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
            print("RECEIVED \(index)")
            if index == 0 {
                source.activate()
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
