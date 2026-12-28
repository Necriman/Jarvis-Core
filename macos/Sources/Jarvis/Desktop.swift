import AppKit
import CoreAudio
import ScreenCaptureKit
import Vision
import FoundationModels

enum Desktop {
    static func perform(_ action: String, _ value: String) async -> String {
        let workspace = NSWorkspace.shared
        let running = workspace.runningApplications.filter { $0.activationPolicy == .regular }
        let russian = UserDefaults.standard.string(forKey: "language") == "RU"
        func failure(_ reason: String) -> String { "Не удалось / " + reason }
        switch action {
        case "chat":
            if #available(macOS 26, *), case .available = SystemLanguageModel.default.availability {
                do {
                    let session = LanguageModelSession(instructions: "You are Jarvis. Give a concise, accurate plain-text answer in the language of the question. You cannot perform actions or access this computer. Never claim to have taken actions.")
                    return try await session.respond(to: value).content
                } catch { return "" }
            }
            return ""
        case "apps":
            return running.compactMap(\.localizedName).sorted().joined(separator: ", ")
        case "show":
            NSApp.activate(ignoringOtherApps: true)
            NSApp.windows.first?.makeKeyAndOrderFront(nil)
            return "OK"
        case "url":
            guard let url = URL(string: value), ["https", "http"].contains(url.scheme),
                  url.host != nil, url.user == nil, url.password == nil, workspace.open(url)
            else { return failure("Couldn’t open this website.") }
            return "Opened the website."
        case "open", "running", "quit", "hide":
            let url = URL(filePath: value).standardizedFileURL
            let name = url.deletingPathExtension().lastPathComponent
            let app = running.first { $0.bundleURL?.standardizedFileURL.path == url.path }
            if action == "running" { return app == nil ? "no" : "yes" }
            if action == "open" {
                guard FileManager.default.fileExists(atPath: url.path), workspace.open(url)
                else { return failure("Couldn’t open " + name + ".") }
                return "Opened " + name + "."
            }
            guard let app, app.processIdentifier != ProcessInfo.processInfo.processIdentifier else {
                return failure("That application is not running or can’t be controlled.")
            }
            if action == "hide" {
                return app.hide() ? "Hid " + name + "." : failure("Couldn’t hide this app.")
            }
            let confirmation = NSAlert()
            confirmation.messageText = russian ? "Закрыть " + name + "?" : "Quit " + name + "?"
            confirmation.addButton(withTitle: russian ? "Отмена" : "Cancel")
            confirmation.addButton(withTitle: russian ? "Закрыть" : "Quit")
            NSApp.activate(ignoringOtherApps: true)
            guard confirmation.runModal() == .alertSecondButtonReturn else { return failure("Cancelled.") }
            return app.terminate() ? "Asked " + name + " to quit." : failure("Couldn’t quit this app.")
        case "read", "screenshot", "image":
            guard CGPreflightScreenCaptureAccess() || CGRequestScreenCaptureAccess() else {
                return failure("Allow Jarvis in System Settings → Privacy & Security → Screen & System Audio Recording, then reopen it.")
            }
            do {
                let image = try await screen()
                if action == "read" { return try await words(in: image) }
                let bitmap = NSBitmapImageRep(cgImage: image)
                if action == "image", let jpg = bitmap.representation(using: .jpeg, properties: [.compressionFactor: 0.75]) {
                    return jpg.base64EncodedString()
                }
                guard action == "screenshot", let data = bitmap.representation(using: .png, properties: [:]) else {
                    return failure("Image conversion failed.")
                }
                let file = URL.picturesDirectory.appending(path: "Jarvis-\(Int(Date.now.timeIntervalSince1970)).png")
                try data.write(to: file, options: .withoutOverwriting)
                return "Saved " + file.lastPathComponent + " in Pictures."
            } catch { return failure("Couldn’t capture the main display. Check screen recording permission.") }
        case "volume", "setVolume", "changeVolume", "mute":
            do { return try Volume.perform(action, value, russian) }
            catch { return failure("The current audio device doesn’t support this control.") }
        default:
            return failure("Unknown desktop action.")
        }
    }

    private static func screen() async throws -> CGImage {
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        guard let display = content.displays.first(where: { $0.displayID == CGMainDisplayID() }) else {
            throw CocoaError(.fileReadUnknown)
        }
        let own = content.applications.filter { $0.processID == ProcessInfo.processInfo.processIdentifier }
        let filter = SCContentFilter(display: display, excludingApplications: own, exceptingWindows: [])
        let options = SCStreamConfiguration()
        options.width = min(2560, Int(CGDisplayPixelsWide(display.displayID)))
        options.height = options.width * display.height / max(1, display.width)
        options.showsCursor = false
        return try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: options)
    }

    @concurrent private static func words(in image: CGImage) async throws -> String {
        let request = VNRecognizeTextRequest()
        request.recognitionLevel = .accurate
        request.recognitionLanguages = ["en-US", "ru-RU"]
        request.automaticallyDetectsLanguage = true
        try VNImageRequestHandler(cgImage: image).perform([request])
        let text = (request.results ?? []).compactMap { $0.topCandidates(1).first?.string }.joined(separator: "\n")
        return text.isEmpty ? "No text detected. / Текст не найден." : String(text.prefix(5000))
    }
}

private enum Volume {
    private static func address(_ selector: AudioObjectPropertySelector,
                                _ scope: AudioObjectPropertyScope = kAudioObjectPropertyScopeOutput) -> AudioObjectPropertyAddress {
        AudioObjectPropertyAddress(mSelector: selector, mScope: scope, mElement: kAudioObjectPropertyElementMain)
    }

    static func perform(_ action: String, _ value: String, _ ru: Bool) throws -> String {
        var device = AudioDeviceID(0)
        var size = UInt32(MemoryLayout<AudioDeviceID>.size)
        var output = address(kAudioHardwarePropertyDefaultOutputDevice, kAudioObjectPropertyScopeGlobal)
        guard AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &output, 0, nil, &size, &device) == noErr else {
            throw CocoaError(.fileReadUnknown)
        }
        if action == "mute" {
            var mute: UInt32 = value == "yes" ? 1 : 0
            var property = address(kAudioDevicePropertyMute)
            guard AudioObjectSetPropertyData(device, &property, 0, nil, size, &mute) == noErr else {
                throw CocoaError(.fileWriteUnknown)
            }
            if ru { return mute == 1 ? "Звук выключен." : "Звук включён." }
            return mute == 1 ? "Muted." : "Unmuted."
        }
        var scalar = Float32(0)
        var property = address(kAudioHardwareServiceDeviceProperty_VirtualMainVolume)
        guard AudioObjectGetPropertyData(device, &property, 0, nil, &size, &scalar) == noErr else {
            throw CocoaError(.fileReadUnknown)
        }
        let current = Int((scalar * 100).rounded())
        guard action != "volume", let number = Int(value) else { return String(current) }
        let level = max(0, min(100, action == "changeVolume" ? current + number : number))
        scalar = Float32(level) / 100
        guard AudioObjectSetPropertyData(device, &property, 0, nil, size, &scalar) == noErr else {
            throw CocoaError(.fileWriteUnknown)
        }
        return (ru ? "Громкость " : "Volume ") + String(level) + "%."
    }
}
