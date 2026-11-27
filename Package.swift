// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "teletty",
    defaultLocalization: "en",
    platforms: [.iOS(.v16), .macOS(.v13)],
    products: [.library(name: "TelettyKit", targets: ["TelettyKit"])],
    targets: [
        .target(name: "TelettyKit", path: "swift/Sources/TelettyKit"),
        .testTarget(name: "TelettyKitTests", dependencies: ["TelettyKit"], path: "swift/Tests/TelettyKitTests"),
    ]
)
