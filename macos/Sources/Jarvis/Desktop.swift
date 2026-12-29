import AppKit
import ApplicationServices
import CoreAudio
import ScreenCaptureKit
import Vision
import FoundationModels

enum Desktop {
    static func perform(_ action: String, _ value: String) async -> String {
        let workspace = NSWorkspace.shared
        let running = workspace.runningApplications.filter { $0.activationPolicy == .regular }
        func failure(_ reason: String) -> String { "Не удалось выполнить: " + reason }
        switch action {
        case "claudeDraft":
            let hint = "Откройте приложение Claude, нажмите в пустое поле сообщения и повторите команду."
            guard AXIsProcessTrusted() else {
                return "Разрешите Jarvis универсальный доступ в настройках конфиденциальности Mac."
            }
            let id = "com.anthropic.claudefordesktop"
            if !running.contains(where: { $0.bundleIdentifier == id }),
               let url = workspace.urlForApplication(withBundleIdentifier: id) {
                _ = try? await workspace.openApplication(at: url, configuration: .init())
            }
            guard let app = NSRunningApplication.runningApplications(withBundleIdentifier: id).first,
                  app.isActive || app.activate(options: []) else { return hint }
            let window = AXUIElementCreateApplication(app.processIdentifier)
            func attribute(_ element: AXUIElement, _ name: String) -> CFTypeRef? {
                var item: CFTypeRef?
                guard AXUIElementCopyAttributeValue(element, name as CFString, &item) == .success else { return nil }
                return item
            }
            for _ in 0..<12 {
                try? await Task.sleep(for: .milliseconds(100))
                guard app.isActive, let raw = attribute(window, kAXFocusedUIElementAttribute),
                      CFGetTypeID(raw) == AXUIElementGetTypeID() else { continue }
                let field = raw as! AXUIElement
                guard let role = attribute(field, kAXRoleAttribute) as? String,
                      role == kAXTextAreaRole || (role == kAXTextFieldRole &&
                        ((attribute(field, "AXDOMClassList") as? [String]) ?? []).contains("ProseMirror")),
                      (attribute(field, kAXSubroleAttribute) as? String) != kAXSecureTextFieldSubrole,
                      let current = attribute(field, kAXValueAttribute) as? String, current.isEmpty,
                      app.isActive, attribute(field, kAXFocusedAttribute) as? Bool == true else { continue }
                guard AXUIElementSetAttributeValue(field, kAXSelectedTextAttribute as CFString, value as CFString) == .success
                else { return hint }
                try? await Task.sleep(for: .milliseconds(150))
                return (attribute(field, kAXValueAttribute) as? String) == value
                    ? "Черновик в Claude готов. Проверьте его и отправьте сами."
                    : "Не удалось проверить ввод. Проверьте черновик в Claude, прежде чем повторить."
            }
            return hint
        case "chat":
            if #available(macOS 26, *), case .available = SystemLanguageModel.default.availability {
                do {
                    let session = LanguageModelSession(instructions: "Ты Джарвис. Вопрос может быть на русском, английском или узбекском, отвечай всегда по-русски, кратко и без разметки. Не пиши, что выполнил действие на компьютере.")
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
            else { return failure("сайт не открылся.") }
            return "Открываю."
        case "open", "running", "quit", "hide":
            let url = URL(filePath: value).standardizedFileURL
            let name = url.deletingPathExtension().lastPathComponent
            let app = running.first { $0.bundleURL?.standardizedFileURL.path == url.path }
            if action == "running" { return app == nil ? "no" : "yes" }
            if action == "open" {
                guard FileManager.default.fileExists(atPath: url.path), workspace.open(url)
                else { return failure(name + " не открывается.") }
                return "Открываю " + name + "."
            }
            guard let app, app.processIdentifier != ProcessInfo.processInfo.processIdentifier else {
                return failure("эта программа не запущена.")
            }
            if action == "hide" {
                return app.hide() ? "Свернул " + name + "." : failure("программа не сворачивается.")
            }
            let confirmation = NSAlert()
            confirmation.messageText = "Закрыть " + name + "?"
            confirmation.addButton(withTitle: "Отмена")
            confirmation.addButton(withTitle: "Закрыть")
            NSApp.activate(ignoringOtherApps: true)
            guard confirmation.runModal() == .alertSecondButtonReturn else { return "Отменено." }
            return app.terminate() ? "Закрываю " + name + "." : failure("программа не закрывается.")
        case "read", "screenshot", "image":
            guard CGPreflightScreenCaptureAccess() || CGRequestScreenCaptureAccess() else {
                return failure("разрешите Jarvis запись экрана в «Системные настройки → Конфиденциальность и безопасность», затем откройте его снова.")
            }
            do {
                let image = try await screen()
                if action == "read" { return try await words(in: image) }
                let bitmap = NSBitmapImageRep(cgImage: image)
                if action == "image", let jpg = bitmap.representation(using: .jpeg, properties: [.compressionFactor: 0.75]) {
                    return jpg.base64EncodedString()
                }
                guard action == "screenshot", let data = bitmap.representation(using: .png, properties: [:]) else {
                    return failure("снимок не сохранился.")
                }
                let file = URL.picturesDirectory.appending(path: "Jarvis-\(Int(Date.now.timeIntervalSince1970)).png")
                try data.write(to: file, options: .withoutOverwriting)
                return "Снимок экрана сохранён в изображениях."
            } catch { return failure("нет снимка экрана. Проверьте разрешение на запись экрана.") }
        case "volume", "setVolume", "changeVolume", "mute":
            do { return try Volume.perform(action, value) }
            catch { return failure("это аудиоустройство не управляется программой.") }
        case "minimize_all":
            running.filter { $0.processIdentifier != ProcessInfo.processInfo.processIdentifier }.forEach { $0.hide() }
            return "Свернул все окна."
        case "key", "shortcut", "lock":
            guard AXIsProcessTrustedWithOptions(["AXTrustedCheckOptionPrompt": true] as CFDictionary) else {
                return failure("разрешите Jarvis «Универсальный доступ» в «Системные настройки → Конфиденциальность и безопасность».")
            }
            let done = action == "key" ? Keys.media(value) : Keys.press(action == "lock" ? "cmd+ctrl q" : value)
            return done ? "Готово." : failure("клавиша не нажалась.")
        default:
            return failure("такого действия нет.")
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
        return text.isEmpty ? "Текст не найден." : String(text.prefix(5000))
    }
}

/// Клавиши, которые есть на клавиатуре Mac. Список закрыт: служба не может прислать произвольный ввод.
private enum Keys {
    private static let special: [String: Int] = ["brightness_up": 2, "brightness_down": 3, "play_pause": 16, "next": 17, "previous": 18]
    private static let codes: [String: CGKeyCode] = [
        "1": 18, "2": 19, "3": 20, "4": 21, "5": 23, "6": 22, "7": 26, "8": 28, "9": 25, "0": 29, "t": 17, "w": 13, "r": 15, "q": 12,
        "[": 33, "]": 30, "=": 24, "-": 27, "tab": 48, "pageup": 116, "pagedown": 121, "up": 126, "down": 125]

    static func media(_ value: String) -> Bool {
        let parts = value.split(separator: " ")
        guard let key = parts.first.flatMap({ special[String($0)] }) else { return false }
        for _ in 0..<min(16, max(1, parts.count > 1 ? Int(parts[1]) ?? 1 : 1)) {
            for state in [0xA, 0xB] {  // нажать и отпустить
                let event = NSEvent.otherEvent(with: .systemDefined, location: .zero, modifierFlags: .init(rawValue: UInt(state << 8)),
                                               timestamp: 0, windowNumber: 0, context: nil, subtype: 8, data1: key << 16 | state << 8, data2: -1)
                guard let press = event?.cgEvent else { return false }
                press.post(tap: .cghidEventTap)
            }
        }
        return true
    }

    static func press(_ value: String) -> Bool {
        let parts = value.split(separator: " ").map(String.init)
        guard parts.count == 2, let code = codes[parts[1]] else { return false }
        var flags: CGEventFlags = []
        for name in parts[0].split(separator: "+") {
            switch name {
            case "cmd": flags.insert(.maskCommand)
            case "ctrl": flags.insert(.maskControl)
            case "shift": flags.insert(.maskShift)
            default: break
            }
        }
        for down in [true, false] {
            guard let event = CGEvent(keyboardEventSource: nil, virtualKey: code, keyDown: down) else { return false }
            event.flags = flags
            event.post(tap: .cghidEventTap)
        }
        return true
    }
}

private enum Volume {
    private static func address(_ selector: AudioObjectPropertySelector,
                                _ scope: AudioObjectPropertyScope = kAudioObjectPropertyScopeOutput) -> AudioObjectPropertyAddress {
        AudioObjectPropertyAddress(mSelector: selector, mScope: scope, mElement: kAudioObjectPropertyElementMain)
    }

    static func perform(_ action: String, _ value: String) throws -> String {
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
            return mute == 1 ? "Звук выключен." : "Звук включён."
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
        return "Громкость " + String(level) + "%."
    }
}
