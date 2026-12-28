import AVFoundation
import CVosk
import Foundation

nonisolated enum Language: String, CaseIterable {
    case russian = "ru", english = "en", uzbek = "uz"

    var title: String {
        switch self {
        case .russian: "По-русски"
        case .english: "По-английски"
        case .uzbek: "По-узбекски"
        }
    }

    var modelName: String {
        switch self {
        case .russian: "vosk-model-small-ru-0.22"
        case .english: "vosk-model-small-en-us-0.15"
        case .uzbek: "vosk-model-small-uz-0.22"
        }
    }
}

/// Одна фраза глазами трёх моделей. Какая права, решает служба: см. choose в mac_engine.py.
nonisolated struct Heard: Sendable {
    let texts: [String: String]

    /// Без имени фразу дальше не отправляем: чужие разговоры не покидают модуль микрофона.
    func worthChecking(expected: Bool) -> Bool {
        if expected { return texts.values.contains { !$0.isEmpty } }
        return texts.values.contains { text in
            text.split(separator: " ").contains { word in
                ["jarvis", "jarves", "jar", "jalb", "james", "джарвис", "джервис", "джарвиз", "жарвис", "чарвис"].contains(word)
            }
        }
    }
}

nonisolated enum VoiceError: LocalizedError {
    case microphone, model, format, recognition

    var errorDescription: String? {
        switch self {
        case .microphone: "Разрешите Jarvis микрофон: «Системные настройки → Конфиденциальность и безопасность → Микрофон»."
        case .model: "Не загрузилась модель речи. Установите Jarvis заново."
        case .format: "Микрофон не найден. Проверьте «Системные настройки → Звук → Вход»."
        case .recognition: "Не удалось разобрать звук. Включите микрофон ещё раз."
        }
    }
}

// A single worker owns every Vosk handle for the lifetime of one listening session.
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

    /// Текст, если модель решила, что фраза закончилась.
    func feed(_ samples: [Int16]) throws -> String? {
        let result = samples.withUnsafeBufferPointer {
            vosk_recognizer_accept_waveform_s(decoder, $0.baseAddress, Int32($0.count))
        }
        guard result >= 0 else { throw VoiceError.recognition }
        return result == 1 ? try parse(vosk_recognizer_result(decoder)) : nil
    }

    /// Закончить фразу сейчас и начать новую.
    func finish() throws -> String {
        try parse(vosk_recognizer_final_result(decoder))
    }

    private func parse(_ json: UnsafePointer<CChar>?) throws -> String {
        guard let json else { throw VoiceError.recognition }
        struct Output: Decodable { var text: String? }
        return try JSONDecoder().decode(Output.self, from: Data(String(cString: json).utf8)).text ?? ""
    }
}

/// Три модели слушают один звук. Конец фразы определяет первая из них, остальные закрывают её на том же месте.
nonisolated final class Listener {
    private let recognizers: [(code: String, recognizer: Recognizer)]

    init(models: URL, rate: Double) throws {
        recognizers = try Language.allCases.map {
            ($0.rawValue, try Recognizer(at: models.appending(path: $0.modelName).path, rate: rate))
        }
    }

    func feed(_ samples: [Int16]) throws -> Heard? {
        var texts: [String: String] = [:]
        for (code, recognizer) in recognizers {
            if let text = try recognizer.feed(samples) { texts[code] = text }
        }
        guard texts.values.contains(where: { !$0.isEmpty }) else { return nil }
        for (code, recognizer) in recognizers where texts[code] == nil { texts[code] = try recognizer.finish() }
        return Heard(texts: texts)
    }

    @concurrent static func run(models: URL, rate: Double, audio: AsyncStream<[Int16]>,
                                receive: @escaping @MainActor @Sendable (Heard) -> Void,
                                level: @escaping @MainActor @Sendable (Double) -> Void) async throws {
        let listener = try Listener(models: models, rate: rate)
        for await samples in audio {
            try Task.checkCancellation()
            let power = samples.reduce(0.0) { $0 + Double($1) * Double($1) } / Double(max(1, samples.count))
            await level(min(1, power.squareRoot() / 5000))
            if let heard = try listener.feed(samples) { await receive(heard) }
        }
    }
}

final class Microphone {
    private var engine: AVAudioEngine?
    private var continuation: AsyncStream<[Int16]>.Continuation?
    private var worker: Task<Void, Never>?

    func start(receive: @escaping @MainActor @Sendable (Heard) -> Void,
               level: @escaping @MainActor @Sendable (Double) -> Void,
               failure: @escaping @MainActor @Sendable (String) -> Void) {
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
                let (stream, sink) = AsyncStream<[Int16]>.makeStream(bufferingPolicy: .bufferingNewest(60))
                continuation = sink
                engine = capture
                Self.tap(node, format: format, sink: sink)
                try capture.start()
                try await Listener.run(models: Bundle.main.resourceURL!, rate: format.sampleRate, audio: stream,
                                       receive: receive, level: level)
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

    func cancel() {
        worker?.cancel()
        worker = nil
        engine?.inputNode.removeTap(onBus: 0)
        engine?.stop()
        engine = nil
        continuation?.finish()
        continuation = nil
    }
}
