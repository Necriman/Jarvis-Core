import AVFoundation
import JarvisUI
import Observation
import SwiftUI

struct Message: Identifiable {
    enum Role { case user, assistant, alarm }
    let id = UUID()
    let time = Date.now
    let role: Role
    let text: String
    var voice = false

    var author: String {
        switch role {
        case .user: "Вы"
        case .assistant: "Jarvis"
        case .alarm: "Напоминание"
        }
    }
}

@MainActor @Observable final class Session: NSObject, AVSpeechSynthesizerDelegate {
    private let engine = Engine()
    private(set) var botStatus = ""
    private(set) var botBusy = false

    func bot(_ action: String, token: String = "") {
        guard ready, !botBusy else { return }
        botBusy = true
        do { try engine.send(["kind": "bot", "action": action, "value": token]) }
        catch { botBusy = false; botStatus = "Нет связи со службой." }
    }
    private let mic = Microphone()
    private let speaker = AVSpeechSynthesizer()
    private var timeout: Task<Void, Never>?
    private var micTimer: Task<Void, Never>?
    private var turn = UUID()
    private var running = false      // вход микрофона открыт
    private var checking = false     // служба решает, назвали ли имя
    private var expecting = false    // следующая фраза — команда, имя не нужно
    private var following = false    // идёт разговор: имя не нужно, но понятность фразы проверит служба
    private var continueTalk = false // после ответа слушать дальше
    private var spokenCommand = false
    private(set) var messages: [Message] = []
    private(set) var tasks: [String] = []
    private(set) var timers: [Reminder] = []
    private(set) var ready = false
    private(set) var busy = false
    private(set) var speaking = false
    private(set) var disconnected = false
    private(set) var level = 0.0
    private(set) var lastTyped: String?
    private(set) var micOn = UserDefaults.standard.object(forKey: "micOn") as? Bool ?? true
    var draft = ""
    var warning: String?
    var language = Language(rawValue: UserDefaults.standard.string(forKey: "mainLanguage") ?? "") ?? .russian {
        didSet { UserDefaults.standard.set(language.rawValue, forKey: "mainLanguage") }
    }
    var voice = UserDefaults.standard.string(forKey: "voice") ?? "" {
        didSet { UserDefaults.standard.set(voice, forKey: "voice") }
    }
    var stillSphere = UserDefaults.standard.bool(forKey: "stillSphere") {
        didSet { UserDefaults.standard.set(stillSphere, forKey: "stillSphere") }
    }
    var readReplies = UserDefaults.standard.bool(forKey: "readReplies") {
        didSet {
            UserDefaults.standard.set(readReplies, forKey: "readReplies")
            if !readReplies { silence() }
        }
    }

    var available: Bool { ready && !busy && !checking }
    var listeningNow: Bool { expecting && running }
    var title: String {
        if disconnected { return "Jarvis отключён" }
        if !ready { return "Подключение…" }
        if busy { return "Готовлю ответ…" }
        if speaking { return "Отвечаю" }
        if listeningNow { return "Слушаю" }
        return micOn ? "Скажите «Джарвис»" : "Микрофон выключен"
    }
    var hint: String {
        if disconnected || !ready || busy || speaking || listeningNow || micOn { return "" }
        return "Jarvis не слушает. Команды можно писать."
    }
    var sphere: SphereMode {
        if disconnected { return .off }
        if busy || !ready { return .thinking }
        if speaking { return .speaking }
        if listeningNow { return .listening }
        return micOn ? .idle : .off
    }

    override init() {
        super.init()
        speaker.delegate = self
        engine.receive = { [weak self] event in self?.receive(event) }
        engine.microphone = { [weak self] value in self?.command(microphone: value) }
    }

    func connect() {
        guard !ready else { return }
        warning = nil
        disconnected = false
        do { try engine.start() }
        catch { fail("Не удалось запустить службу. Откройте Jarvis целиком, как его поставил установщик.") }
    }

    func close() {
        stopListening()
        silence()
        engine.stop()
    }

    private func fail(_ reason: String) {
        close()
        ready = false
        busy = false
        checking = false
        disconnected = true
        warning = reason
    }

    private func receive(_ event: Event) {
        if let list = event.tasks { tasks = list }
        if let list = event.timers { timers = list }
        let text = event.text ?? ""
        switch event.kind {
        case "bot":
            botBusy = false
            botStatus = text
        case "ready":
            botBusy = false
            ready = true
            listenIfNeeded()
        case "ignored":  // чужой разговор или видео
            checking = false
        case "named":    // сказали только имя: дальше команда
            checking = false
            expect(seconds: 8)
        case "heard":
            checking = false
            begin(text, voice: true)
        case "reply":
            busy = false
            append(.assistant, text)
            continueTalk = event.listen == "yes"
            if readReplies || spokenCommand { speak(text) } else { resume() }
            spokenCommand = false
        case "alarm":
            append(.alarm, text)
            NSSound(named: "Glass")?.play()
            NSApp.requestUserAttention(.informationalRequest)
            if !speaking { speak(text) }
        case "reset":
            busy = false
            messages.removeAll()
            listenIfNeeded()
        case "error": fail(text)
        default: break
        }
    }

    private func append(_ role: Message.Role, _ text: String, voice: Bool = false) {
        messages.append(Message(role: role, text: text, voice: voice))
        if messages.count > 300 { messages.removeFirst() }
    }

    private func begin(_ text: String, voice: Bool) {
        warning = nil
        busy = true
        stopListening()
        silence()
        spokenCommand = voice
        append(.user, text, voice: voice)
    }

    func send(_ value: String) {
        let text = value.trimmingCharacters(in: .whitespacesAndNewlines)
        guard available, !text.isEmpty else { return }
        guard text.unicodeScalars.count <= 2000 else {
            warning = "Не больше 2000 символов."
            return
        }
        lastTyped = text
        if value == draft { draft = "" }
        begin(text, voice: false)
        do { try engine.send(["text": text]) }
        catch { fail("Служба Jarvis остановилась.") }
    }

    func clear() {
        guard available else { return }
        busy = true
        stopListening()
        silence()
        do { try engine.send(["kind": "reset"]) }
        catch { fail("Служба Jarvis остановилась.") }
    }

    // MARK: Микрофон

    /// Выключенный микрофон закрыт по-настоящему: оранжевая точка macOS гаснет.
    func setMic(_ on: Bool, returnAfter seconds: Int = 0) {
        micTimer?.cancel()
        micOn = on
        UserDefaults.standard.set(on, forKey: "micOn")
        if on { listenIfNeeded() } else { stopListening() }
        if !on, seconds > 0 {
            micTimer = Task { [weak self] in
                try? await Task.sleep(for: .seconds(seconds))
                if !Task.isCancelled { self?.setMic(true) }
            }
        }
    }

    private func command(microphone value: String) {
        let parts = value.split(separator: " ")
        setMic(parts.first == "on", returnAfter: parts.count > 1 ? Int(parts[1]) ?? 0 : 0)
    }

    /// Кнопка F2: сказать команду без имени.
    func talk() {
        guard available else { return }
        if listeningNow { return interrupt() }
        silence()
        if !micOn { setMic(true) }
        listenIfNeeded()
        expect(seconds: 10)
    }

    func interrupt() {
        silence()
        timeout?.cancel()
        expecting = false
    }

    private func expect(seconds: Int, talk: Bool = false) {
        guard running else { return }
        expecting = true
        following = talk
        timeout?.cancel()
        timeout = Task { [weak self] in
            try? await Task.sleep(for: .seconds(seconds))
            if !Task.isCancelled { self?.expecting = false }
        }
    }

    private func stopListening() {
        turn = UUID()
        timeout?.cancel()
        mic.cancel()
        running = false
        expecting = false
        level = 0
    }

    private func listenIfNeeded() {
        guard micOn, ready, !busy, !speaking, !running else { return }
        running = true
        let current = turn
        mic.start { [weak self] heard in
            guard let self, current == self.turn else { return }
            self.receive(heard)
        } level: { [weak self] value in
            guard let self, current == self.turn, self.listeningNow else { return }
            self.level = value
        } failure: { [weak self] reason in
            guard let self, current == self.turn else { return }
            self.setMic(false)
            self.warning = reason
        }
    }

    private func receive(_ heard: Heard) {
        guard !checking, !busy, heard.worthChecking(expected: expecting) else { return }
        checking = true
        var fields = heard.texts
        fields["kind"] = "voice"
        fields["main"] = language.rawValue
        fields["expected"] = !expecting ? "no" : following ? "talk" : "yes"
        do { try engine.send(fields) }
        catch { fail("Служба Jarvis остановилась.") }
    }

    // MARK: Голос

    func preview() { speak("Здравствуйте. Так звучит мой голос.") }

    private func speak(_ text: String) {
        stopListening()
        let utterance = AVSpeechUtterance(string: String(text.prefix(1400)))
        utterance.voice = AVSpeechSynthesisVoice(identifier: voice) ?? AVSpeechSynthesisVoice(language: "ru-RU")
        speaking = true
        speaker.speak(utterance)
    }

    func silence() {
        continueTalk = false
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
            resume()
        }
    }

    /// Снова слушать; в разговоре — несколько секунд без имени.
    private func resume() {
        listenIfNeeded()
        if continueTalk { expect(seconds: 10, talk: true) }
        continueTalk = false
    }
}
