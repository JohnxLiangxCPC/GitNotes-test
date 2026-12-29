import XCTest

final class Launch: XCTestCase {
    func testRelaunch() {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "org.example.probe")
        for expected in ["已寫入", "已讀回"] {
            app.launch()
            XCTAssertTrue(app.wait(for: .runningForeground, timeout: 45))
            let open = app.buttons["啟動驗證"]
            XCTAssertTrue(open.waitForExistence(timeout: 40))
            open.tap()
            let close = app.buttons[expected]
            XCTAssertTrue(close.waitForExistence(timeout: 15))
            close.tap()
            XCTAssertTrue(open.waitForExistence(timeout: 15))
            app.terminate()
        }
    }
}
