// swift-tools-version: 6.2
import Foundation
import PackageDescription

let dependencies = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
    .appendingPathComponent("Dependencies").path
let style: [SwiftSetting] = [.defaultIsolation(MainActor.self), .enableUpcomingFeature("NonisolatedNonsendingByDefault")]

let package = Package(name: "Jarvis", platforms: [.macOS(.v14)], targets: [
    .target(name: "CVosk"),
    // Оформление общее для приложения и установщика: сфера, логотип, подпись авторов, кнопки.
    .target(name: "JarvisUI", swiftSettings: style),
    .executableTarget(name: "Jarvis", dependencies: ["CVosk", "JarvisUI"], swiftSettings: style, linkerSettings: [
        .unsafeFlags(["-L", dependencies, "-Xlinker", "-rpath", "-Xlinker", "@executable_path/../Frameworks"]),
        .linkedLibrary("vosk")
    ]),
    .executableTarget(name: "JarvisSetup", dependencies: ["JarvisUI"], swiftSettings: style),
    .testTarget(name: "JarvisTests", dependencies: ["Jarvis", "JarvisUI"], path: "Tests",
                linkerSettings: [.unsafeFlags(["-L", dependencies, "-Xlinker", "-rpath", "-Xlinker", dependencies])])
])
