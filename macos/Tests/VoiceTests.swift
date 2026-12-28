import Foundation
import Testing
@testable import Jarvis
@testable import JarvisUI

@Test func strangersSpeechStaysInTheMicrophone() {
    let foreign = Heard(texts: ["ru": "говорят он всё понимает", "en": "they say", "uz": "beshtadan"])
    #expect(!foreign.worthChecking(expected: false))
    #expect(foreign.worthChecking(expected: true))
    #expect(Heard(texts: ["ru": "джарвис который час"]).worthChecking(expected: false))
    #expect(!Heard(texts: ["ru": "", "en": ""]).worthChecking(expected: true))
}

@Test func sphereIsDrawn() throws {
    let renderer = SphereRenderer(count: 20_000)
    let image = try #require(renderer.image(size: 200, phase: 2.4, level: 0.3, yaw: 0.2, pitch: 0))
    let data = try #require(image.dataProvider?.data) as Data
    #expect(Array(data[0..<3]) == [10, 12, 15])  // угол сливается с окном
    #expect(data.enumerated().filter { $0.offset % 4 == 2 && $0.element > 120 }.count > 2000)
}

/// Фразы, записанные голосами macOS (test-voice.sh), проходят через настоящие модели.
@Test(.enabled(if: ProcessInfo.processInfo.environment["JARVIS_SAMPLES"] != nil))
func speechSamples() throws {
    let env = ProcessInfo.processInfo.environment
    let models = URL(filePath: try #require(env["JARVIS_MODELS"]))
    let samples = URL(filePath: try #require(env["JARVIS_SAMPLES"]))
    for (code, expected) in [("en", "jarvis what time is it"), ("ru", "джарвис который час")] {
        let file = try Data(contentsOf: samples.appending(path: "sample-\(code).pcm"))
        let pcm = file.withUnsafeBytes { Array($0.bindMemory(to: Int16.self)) } + Array(repeating: Int16(0), count: 96000)
        let listener = try Listener(models: models, rate: 48000)
        var heard: Heard?
        for i in stride(from: 0, to: pcm.count, by: 4096) where heard == nil {
            heard = try listener.feed(Array(pcm[i..<min(i + 4096, pcm.count)]))
        }
        let phrase = try #require(heard)
        #expect(phrase.texts[code] == expected)
        #expect(phrase.worthChecking(expected: false))
    }
}

@Test(.enabled(if: ProcessInfo.processInfo.environment["JARVIS_CHAT_TEST"] != nil))
func localAnswer() async {
    let result = await Desktop.perform("chat", "Столица Франции?")
    #expect(result.contains("Париж"))
}
