import SwiftUI
import AVFoundation
import Observation

struct Message: Identifiable {
    enum Role { case user, assistant, alarm }
    let id = UUID()
    let role: Role
    let text: String
}

@MainActor @Observable final class Session: NSObject, AVSpeechSynthesizerDelegate {
    private let engine = Engine()
    private let mic = Microphone()
    private let speaker = AVSpeechSynthesizer()
    private var timeout: Task<Void, Never>?
    private var currentTurn = UUID()
    private var wakeDeadline: Date?
    private var voiceCommand = false
    private(set) var messages: [Message] = []
    private(set) var tasks: [String] = []
    private(set) var timers: [Reminder] = []
    private(set) var ready = false
    private(set) var busy = false
    private(set) var listening = false
    private(set) var handsFree = false
    private(set) var speaking = false
    private(set) var partial = ""
    private(set) var disconnected = false
    var draft = ""
    var warning: String?
    var showPlan = false
    var language = Language(rawValue: UserDefaults.standard.string(forKey: "language") ?? "") ??
        (Locale.preferredLanguages.first?.hasPrefix("ru") == true ? .russian : .english) {
        didSet {
            UserDefaults.standard.set(language.rawValue, forKey: "language")
            stopListening()
            listenIfNeeded()
        }
    }
    var readReplies = UserDefaults.standard.bool(forKey: "readReplies") {
        didSet {
            UserDefaults.standard.set(readReplies, forKey: "readReplies")
            if !readReplies { silence() }
        }
    }

    var ru: Bool { language == .russian }
    var available: Bool { ready && !busy }
    var status: String {
        if disconnected { return ru ? "Нет связи" : "Disconnected" }
        if !ready { return ru ? "Запуск" : "Starting" }
        if busy { return ru ? "Думаю" : "Thinking" }
        if speaking { return ru ? "Отвечаю" : "Speaking" }
        if listening {
            if handsFree && wakeDeadline == nil { return ru ? "Скажите «Джарвис»" : "Say “Jarvis”" }
            return ru ? "Слушаю" : "Listening"
        }
        return ru ? "На связи" : "Ready"
    }

    override init() {
        super.init()
        speaker.delegate = self
        engine.receive = { [weak self] event in self?.receive(event) }
    }

    func connect() {
        guard !ready else { return }
        warning = nil
        disconnected = false
        do { try engine.start() }
        catch { fail("Couldn’t launch the command service. Reopen the complete Jarvis app.") }
    }

    func close() {
        handsFree = false
        stopListening()
        silence()
        engine.stop()
    }

    private func fail(_ reason: String) {
        close()
        ready = false
        busy = false
        disconnected = true
        warning = reason
    }

    private func receive(_ event: Event) {
        if let list = event.tasks { tasks = list }
        if let list = event.timers { timers = list }
        let text = event.text ?? ""
        switch event.kind {
        case "ready":
            ready = true
        case "reply":
            busy = false
            append(.assistant, text)
            if readReplies || voiceCommand { speak(text) }
            else { listenIfNeeded() }
            voiceCommand = false
        case "alarm":
            var alert = text
            if !ru {
                alert = alert.replacingOccurrences(of: "Время вышло", with: "Time’s up")
                    .replacingOccurrences(of: "Напоминаю: ", with: "Reminder: ")
            }
            append(.alarm, alert)
            NSSound(named: "Glass")?.play()
            NSApp.requestUserAttention(.informationalRequest)
            if readReplies && !speaking { speak(alert) }
        case "reset":
            busy = false
            messages.removeAll()
            listenIfNeeded()
        case "error": fail(text)
        default: break
        }
    }

    private func append(_ role: Message.Role, _ text: String) {
        messages.append(Message(role: role, text: text))
        if messages.count > 150 { messages.removeFirst() }
    }

    func send(_ value: String, voice: Bool = false) {
        let text = value.trimmingCharacters(in: .whitespacesAndNewlines)
        guard available, !text.isEmpty else { return }
        guard text.unicodeScalars.count <= 2000 else {
            warning = ru ? "Максимум 2000 символов." : "Use 2,000 characters or fewer."
            return
        }
        warning = nil
        busy = true
        stopListening()
        silence()
        voiceCommand = voice
        if value == draft { draft = "" }
        append(.user, text)
        do { try engine.send(["text": text]) }
        catch { fail(error.localizedDescription) }
    }

    func clear() {
        guard available else { return }
        busy = true
        stopListening()
        silence()
        do { try engine.send(["kind": "reset"]) }
        catch { fail(error.localizedDescription) }
    }

    func toggleWake() {
        handsFree.toggle()
        if handsFree {
            stopListening()
            listenIfNeeded()
        } else { stopListening() }
    }

    func toggleMic() {
        if listening {
            if handsFree {
                handsFree = false
                stopListening()
            } else {
                mic.finish()
                setTimeout(seconds: 2)
            }
        } else if available {
            silence()
            startListening()
        }
    }

    func stopListening() {
        currentTurn = UUID()
        timeout?.cancel()
        mic.cancel()
        partial = ""
        listening = false
        wakeDeadline = nil
    }

    private func listenIfNeeded() {
        if handsFree && available && !speaking && !listening { startListening() }
    }

    private func startListening() {
        guard !listening else { return }
        listening = true
        warning = nil
        let turn = currentTurn
        mic.start(language: language) { [weak self] result in
            guard let self, turn == self.currentTurn else { return }
            self.receiveSpeech(result)
        } failure: { [weak self] reason in
            guard let self, turn == self.currentTurn else { return }
            self.handsFree = false
            self.stopListening()
            self.warning = reason
        }
        if !handsFree { setTimeout(seconds: 15) }
    }

    private func setTimeout(seconds: Int) {
        timeout?.cancel()
        timeout = Task { [weak self] in
            try? await Task.sleep(for: .seconds(seconds))
            guard !Task.isCancelled, let self else { return }
            if self.handsFree { self.wakeDeadline = nil; self.partial = "" }
            else {
                self.stopListening()
                self.warning = self.ru ? "Не расслышал. Попробуйте ещё раз." : "I didn’t catch that. Try the microphone again."
            }
        }
    }

    private func receiveSpeech(_ result: Transcript) {
        guard !result.text.isEmpty else { return }
        let command: String
        if handsFree, (wakeDeadline ?? .distantPast) < .now {
            guard let request = result.afterWake else { return }
            command = request
        } else { command = result.afterWake ?? result.text }
        partial = command
        guard result.final else { return }
        if command.isEmpty {
            wakeDeadline = Date.now.addingTimeInterval(8)
            setTimeout(seconds: 8)
        } else { send(command, voice: true) }
    }

    private func speak(_ text: String) {
        stopListening()
        let utterance = AVSpeechUtterance(string: String(text.prefix(1400)))
        let cyrillic = text.range(of: "[а-яА-ЯёЁ]", options: .regularExpression) != nil
        utterance.voice = AVSpeechSynthesisVoice(language: cyrillic ? "ru-RU" : "en-US")
        speaking = true
        speaker.speak(utterance)
    }

    func silence() {
        speaker.stopSpeaking(at: .immediate)
        speaking = false
    }

    nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didFinish utterance: AVSpeechUtterance) {
        Task { @MainActor in endedSpeech() }
    }

    nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didCancel utterance: AVSpeechUtterance) {
        Task { @MainActor in endedSpeech() }
    }

    private func endedSpeech() {
        if !speaker.isSpeaking {
            speaking = false
            listenIfNeeded()
        }
    }
}
