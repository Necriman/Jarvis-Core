import Foundation

nonisolated struct Reminder: Codable, Hashable {
    let text: String
    let due: Double
    var date: Date { Date(timeIntervalSince1970: due) }
}

nonisolated struct Event: Decodable {
    var kind: String
    var text: String?
    var action: String?
    var value: String?
    var listen: String?
    var tasks: [String]?
    var timers: [Reminder]?
}

final class Engine {
    private var process: Process?
    private var writer: FileHandle?
    private var reader: Task<Void, Never>?
    var receive: ((Event) -> Void)?
    var microphone: ((String) -> Void)?  // «выключи микрофон» сказали голосом

    func start() throws {
        guard process == nil else { return }
        let worker = Process()
        let input = Pipe(), output = Pipe()
        worker.executableURL = Bundle.main.resourceURL?.appending(path: "JarvisCore/JarvisCore")
        worker.standardInput = input
        worker.standardOutput = output
        try worker.run()
        process = worker
        writer = input.fileHandleForWriting
        reader = Task { [weak self] in
            do {
                for try await line in output.fileHandleForReading.bytes.lines {
                    guard !Task.isCancelled else { return }
                    let event = try JSONDecoder().decode(Event.self, from: Data(line.utf8))
                    if event.kind == "action", let action = event.action {
                        let result: String
                        if action == "microphone" {
                            self?.microphone?(event.value ?? "")
                            result = "OK"
                        } else { result = await Desktop.perform(action, event.value ?? "") }
                        guard !Task.isCancelled else { return }
                        try self?.send(["kind": "result", "value": result])
                    } else {
                        self?.receive?(event)
                    }
                }
            } catch {
                // A crashed or malformed helper must not leave the composer locked.
            }
            if !Task.isCancelled {
                self?.stop()
                self?.receive?(Event(kind: "error", text: "Служба Jarvis остановилась. Нажмите «Запустить»."))
            }
        }
    }

    func send(_ fields: [String: String]) throws {
        guard let writer, process?.isRunning == true else { throw CocoaError(.fileWriteUnknown) }
        var data = try JSONEncoder().encode(fields)
        data.append(0x0A)
        try writer.write(contentsOf: data)
    }

    func stop() {
        reader?.cancel()
        reader = nil
        try? writer?.close()
        writer = nil
        if process?.isRunning == true { process?.terminate() }
        process = nil
    }
}
