import SwiftUI

// XCTest requires a target app. The separate release under test is installed by simctl.
@main
struct Host: App {
    var body: some Scene {
        WindowGroup { Text("Simulator test host") }
    }
}
