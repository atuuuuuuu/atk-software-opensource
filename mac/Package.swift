// swift-tools-version:6.0
import PackageDescription

let package = Package(
    name: "ATK",
    platforms: [.macOS(.v14)],
    products: [
        .library(name: "ATKCore", targets: ["ATKCore"]),
        .executable(name: "ATK", targets: ["ATKApp"]),
    ],
    targets: [
        .target(name: "ATKCore", resources: [.copy("Resources/atk.json")], linkerSettings: [.linkedFramework("IOKit")]),
        .executableTarget(name: "ATKApp", dependencies: ["ATKCore"]),
        .testTarget(name: "ATKCoreTests", dependencies: ["ATKCore"]),
    ]
)
