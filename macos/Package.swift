// swift-tools-version: 6.2
import Foundation
import PackageDescription

let dependencies = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
    .appendingPathComponent("Dependencies").path

let package = Package(name: "Jarvis", platforms: [.macOS(.v14)], targets: [
    .target(name: "CVosk"),
    .executableTarget(name: "Jarvis", dependencies: ["CVosk"],
        swiftSettings: [.defaultIsolation(MainActor.self), .enableUpcomingFeature("NonisolatedNonsendingByDefault")],
        linkerSettings: [
            .unsafeFlags(["-L", dependencies, "-Xlinker", "-rpath", "-Xlinker", "@executable_path/../Frameworks"]),
            .linkedLibrary("vosk")
        ]),
    .testTarget(name: "JarvisTests", dependencies: ["Jarvis"], path: "Tests", linkerSettings: [.unsafeFlags(["-Xlinker", "-rpath", "-Xlinker", dependencies])])
])
