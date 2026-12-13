import AppKit
import SwiftUI

struct ATKApp: App {
    @State private var store = Store()

    var body: some Scene {
        Window("ATK", id: "main") {
            MainView().environment(store)
        }
        .defaultSize(width: 980, height: 720)

        MenuBarExtra {
            MenuBarView().environment(store)
        } label: {
            Image(systemName: store.state == .offline ? "computermouse" : "computermouse.fill")
        }
    }
}

// `swift run` starts a bare executable: make it a regular app with a Dock icon and menus.
NSApplication.shared.setActivationPolicy(.regular)
ATKApp.main()
