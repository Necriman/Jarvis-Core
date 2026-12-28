import Testing
import Foundation
@testable import Jarvis

@Test func wakeRequiresNameAtStart() {
    #expect(Transcript(text: "hello jarvis", final: true).afterWake == nil)
    #expect(Transcript(text: "jarvis what time is it", final: true).afterWake == "what time is it")
    #expect(Transcript(text: "джарвис который час", final: true).afterWake == "который час")
    #expect(Transcript(text: "jarvis", final: true).afterWake == "")
}

@Test(.enabled(if: ProcessInfo.processInfo.environment["JARVIS_SAMPLES"] != nil))
func speechSamples() throws {
    let env = ProcessInfo.processInfo.environment
    let source = URL(filePath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
    let models = env["JARVIS_MODELS"].map { URL(filePath: $0) } ?? source.appending(path: "Dependencies")
    let samples = URL(filePath: try #require(env["JARVIS_SAMPLES"]))
    for language in Language.allCases {
        let url = samples.appending(path: "sample-\(language.rawValue.lowercased()).pcm")
        let file = try Data(contentsOf: url)
        let pcm = file.withUnsafeBytes { Array($0.bindMemory(to: Int16.self)) }
        let recognizer = try Recognizer(at: models.appending(path: language.modelName).path, rate: 48000)
        var transcript: Transcript?
        let audio = pcm + Array(repeating: Int16(0), count: 96000)
        for i in stride(from: 0, to: audio.count, by: 4096) {
            let part = try recognizer.feed(Array(audio[i..<min(i + 4096, audio.count)]))
            if part.final && !part.text.isEmpty { transcript = part; break }
        }
        let command = try #require(transcript?.afterWake)
        #expect(command == (language == .english ? "what time is it" : "который час"))
    }
}

@Test(.enabled(if: ProcessInfo.processInfo.environment["JARVIS_CHAT_TEST"] != nil))
func localAnswer() async {
    let result = await Desktop.perform("chat", "What is the capital of France?")
    #expect(result.lowercased().contains("paris"))
}
