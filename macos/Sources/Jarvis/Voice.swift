import AVFoundation
import CVosk
import Foundation

nonisolated enum Language: String, CaseIterable {
    case english = "EN"
    case russian = "RU"

    var modelName: String {
        self == .english ? "vosk-model-small-en-us-0.15" : "vosk-model-small-ru-0.22"
    }
}

nonisolated struct Transcript: Sendable {
    let text: String
    let final: Bool

    var afterWake: String? {
        let words = text.lowercased().split(separator: " ")
        guard let first = words.first, ["jarvis", "джарвис", "джервис", "джарвиз", "жарвис"].contains(first)
        else { return nil }
        return words.dropFirst().joined(separator: " ")
    }
}

nonisolated enum VoiceError: LocalizedError {
    case microphone, model, format, recognition

    var errorDescription: String? {
        switch self {
        case .microphone: "Allow Jarvis to use the microphone in System Settings → Privacy & Security → Microphone."
        case .model: "Couldn’t load the bundled speech model. Reopen the complete Jarvis app."
        case .format: "No usable microphone input. Check Sound → Input in System Settings."
        case .recognition: "Couldn’t transcribe this audio. Try the microphone again."
        }
    }
}

// A single worker owns both Vosk handles for the lifetime of one listening session.
nonisolated final class Recognizer {
    private let model: OpaquePointer
    private let decoder: OpaquePointer

    init(at path: String, rate: Double) throws {
        vosk_set_log_level(-1)
        guard let handle = vosk_model_new(path) else { throw VoiceError.model }
        guard let recognizer = vosk_recognizer_new(handle, Float(rate)) else {
            vosk_model_free(handle)
            throw VoiceError.model
        }
        model = handle
        decoder = recognizer
    }

    deinit {
        vosk_recognizer_free(decoder)
        vosk_model_free(model)
    }

    func feed(_ samples: [Int16]) throws -> Transcript {
        let result = samples.withUnsafeBufferPointer {
            vosk_recognizer_accept_waveform_s(decoder, $0.baseAddress, Int32($0.count))
        }
        guard result >= 0 else { throw VoiceError.recognition }
        let json = result == 1 ? vosk_recognizer_result(decoder) : vosk_recognizer_partial_result(decoder)
        return try parse(json, final: result == 1)
    }

    func finish() throws -> Transcript {
        try parse(vosk_recognizer_final_result(decoder), final: true)
    }

    private func parse(_ json: UnsafePointer<CChar>?, final: Bool) throws -> Transcript {
        guard let json else { throw VoiceError.recognition }
        struct Output: Decodable { var partial: String?; var text: String? }
        let output = try JSONDecoder().decode(Output.self, from: Data(String(cString: json).utf8))
        return Transcript(text: output.text ?? output.partial ?? "", final: final)
    }

    @concurrent static func run(path: String, rate: Double, audio: AsyncStream<[Int16]>,
                                receive: @MainActor @Sendable (Transcript) -> Void) async throws {
        let recognizer = try Recognizer(at: path, rate: rate)
        var previous = ""
        for await samples in audio {
            try Task.checkCancellation()
            let result = try recognizer.feed(samples)
            guard result.final || result.text != previous else { continue }
            previous = result.final ? "" : result.text
            await receive(result)
        }
        try Task.checkCancellation()
        await receive(try recognizer.finish())
    }
}

final class Microphone {
    private var engine: AVAudioEngine?
    private var continuation: AsyncStream<[Int16]>.Continuation?
    private var worker: Task<Void, Never>?

    func start(language: Language, receive: @escaping @MainActor (Transcript) -> Void,
               failure: @escaping @MainActor (String) -> Void) {
        cancel()
        worker = Task {
            do {
                guard await AVCaptureDevice.requestAccess(for: .audio) else { throw VoiceError.microphone }
                try Task.checkCancellation()
                let capture = AVAudioEngine()
                let node = capture.inputNode
                let format = node.outputFormat(forBus: 0)
                guard format.channelCount > 0, format.sampleRate >= 16_000, format.commonFormat == .pcmFormatFloat32
                else { throw VoiceError.format }
                let path = Bundle.main.resourceURL!.appending(path: language.modelName).path
                let (stream, sink) = AsyncStream<[Int16]>.makeStream(bufferingPolicy: .bufferingNewest(60))
                continuation = sink
                engine = capture
                Self.tap(node, format: format, sink: sink)
                try capture.start()
                try await Recognizer.run(path: path, rate: format.sampleRate, audio: stream, receive: receive)
            } catch {
                if !Task.isCancelled {
                    self.cancel()
                    failure(error.localizedDescription)
                }
            }
        }
    }

    nonisolated private static func tap(_ input: AVAudioInputNode, format: AVAudioFormat,
                                       sink: AsyncStream<[Int16]>.Continuation) {
        input.installTap(onBus: 0, bufferSize: 4096, format: format) { buffer, _ in
            guard let samples = buffer.floatChannelData?[0] else { return }
            let stride = buffer.stride
            let pcm = (0..<Int(buffer.frameLength)).map { i in
                Int16(max(-1, min(1, samples[i * stride])) * 32767)
            }
            sink.yield(pcm)
        }
    }

    func finish() {
        engine?.inputNode.removeTap(onBus: 0)
        engine?.stop()
        engine = nil
        continuation?.finish()
        continuation = nil
    }

    func cancel() {
        worker?.cancel()
        worker = nil
        finish()
    }
}
