import AppKit
import JarvisUI
import Observation
import SwiftUI

/// Установщик в том же виде, что Jarvis-Setup.exe для Windows.
@main struct SetupApp: App {
    @State private var setup = Setup()

    var body: some Scene {
        Window("Установка Jarvis Core", id: "setup") {
            SetupView(setup: setup).preferredColorScheme(.dark)
                .onDisappear { NSApp.terminate(nil) }
        }
        .windowStyle(.hiddenTitleBar)
        .windowResizability(.contentSize)
    }
}

struct SetupView: View {
    @Bindable var setup: Setup

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                BrandMark(size: 32)
                Text("Jarvis Core").font(.system(size: 20, weight: .semibold)).padding(.leading, 4)
                Spacer()
                Signature(mark: false)
            }
            .padding(.bottom, 18)
            HStack(alignment: .top, spacing: 40) {
                VStack(spacing: 4) {
                    Sphere(mode: setup.working ? .thinking : .idle).frame(width: 316, height: 292)
                    Text(setup.status).font(.system(size: 18, weight: .semibold))
                    Text(setup.details).font(.system(size: 12)).foregroundStyle(setup.failed ? Color.failure : Color.muted)
                        .multilineTextAlignment(.center).frame(width: 316, height: 48, alignment: .top)
                }
                VStack(alignment: .leading, spacing: 0) {
                    Text("Папка установки").font(.system(size: 13)).foregroundStyle(Color.muted).padding(.bottom, 7)
                    HStack(spacing: 10) {
                        Text(setup.folder.path(percentEncoded: false)).lineLimit(1).truncationMode(.middle)
                            .frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal, 13).frame(height: 44)
                            .background(Color.field, in: RoundedRectangle(cornerRadius: 9))
                            .overlay(RoundedRectangle(cornerRadius: 9).stroke(Color.border))
                        Button("Обзор…") { setup.choose() }.buttonStyle(JarvisButton(height: 44))
                    }
                    Toggle("Qwen 3.5 для диалога", isOn: $setup.qwen).padding(.top, 28)
                    Toggle("Открыть после установки", isOn: $setup.openAfter).padding(.top, 24)
                    Spacer()
                    if setup.working {
                        ProgressView(value: setup.progress).tint(Color.glow).padding(.bottom, 16)
                    }
                    Button { setup.finished ? setup.finish() : setup.install() } label: {
                        Text(setup.finished ? "Готово" : setup.failed ? "Повторить" : "Установить").frame(maxWidth: .infinity)
                    }
                    .buttonStyle(JarvisButton(.primary, height: 48)).keyboardShortcut(.defaultAction)
                    .disabled(setup.working)
                }
                .toggleStyle(JarvisSwitch()).disabled(setup.working)
                .frame(width: 348, height: 340)
            }
        }
        .padding(.horizontal, 28).padding(.top, 34).padding(.bottom, 20)
        .frame(width: 760, height: 480)
        .foregroundStyle(Color.ink)
        .background(Color.surface.ignoresSafeArea())
    }
}

@Observable final class Setup {
    private static let bundleID = "local.jarviscore.mac"
    private(set) var folder = FileManager.default.isWritableFile(atPath: "/Applications")
        ? URL(filePath: "/Applications") : URL.homeDirectory.appending(path: "Applications")
    private(set) var status = "Готов к установке"
    private(set) var details = "Qwen скачается из интернета. С ней нужно около 4 ГБ на диске."
    private(set) var progress = 0.0
    private(set) var working = false
    private(set) var failed = false
    private(set) var finished = false
    var qwen = true
    var openAfter = true

    private var target: URL { folder.appending(path: "Jarvis.app") }

    func choose() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.directoryURL = folder
        if panel.runModal() == .OK, let url = panel.url { folder = url }
    }

    func install() {
        working = true
        failed = false
        progress = 0.02
        status = "Устанавливаю"
        details = "Копирую программу"
        Task {
            do {
                try await closeRunning()
                guard let source = Bundle.main.resourceURL?.appending(path: "Jarvis.app") else { throw SetupError("Установщик неполный. Скачайте его заново.") }
                try await Self.copy(source, to: target, id: Self.bundleID)
                progress = qwen ? 0.08 : 1
                if qwen { try await installQwen() }
                finished = true
                status = "Jarvis установлен"
                details = "Скажите «Джарвис» и команду."
            } catch {
                failed = true
                status = "Не получилось"
                details = (error as? SetupError)?.text ?? error.localizedDescription
            }
            working = false
        }
    }

    func finish() {
        if openAfter { NSWorkspace.shared.open(target) }
        NSApp.terminate(nil)
    }

    /// Попросить старую версию закрыться самой: таймеры она успеет сохранить.
    private func closeRunning() async throws {
        let running = NSRunningApplication.runningApplications(withBundleIdentifier: Self.bundleID)
        running.forEach { $0.terminate() }
        for _ in 0..<40 where running.contains(where: { !$0.isTerminated }) { try await Task.sleep(for: .milliseconds(200)) }
        if running.contains(where: { !$0.isTerminated }) { throw SetupError("Закройте Jarvis и повторите установку.") }
    }

    /// Новая версия копируется рядом и только потом занимает место старой. Чужую программу с тем же именем не трогаем.
    @concurrent private static func copy(_ source: URL, to target: URL, id: String) async throws {
        let files = FileManager.default
        try files.createDirectory(at: target.deletingLastPathComponent(), withIntermediateDirectories: true)
        if files.fileExists(atPath: target.path), Bundle(url: target)?.bundleIdentifier != id {
            throw SetupError("В этой папке уже есть другая программа Jarvis. Выберите другую папку.")
        }
        let fresh = target.deletingLastPathComponent().appending(path: ".Jarvis-\(UUID().uuidString).app")
        do {
            try files.copyItem(at: source, to: fresh)
            if files.fileExists(atPath: target.path) { _ = try files.replaceItemAt(target, withItemAt: fresh) }
            else { try files.moveItem(at: fresh, to: target) }
        } catch {
            try? files.removeItem(at: fresh)
            throw SetupError("Не удалось записать в эту папку. Выберите другую или проверьте место на диске.")
        }
    }

    private func installQwen() async throws {
        struct Line: Decodable { var kind: String; var text: String?; var value: String? }
        let worker = Process(), output = Pipe()
        worker.executableURL = target.appending(path: "Contents/Resources/JarvisCore/JarvisCore")
        worker.arguments = ["--install-qwen"]
        worker.standardOutput = output
        try worker.run()
        var problem: String? = "Загрузка Qwen прервалась. Повторите: она продолжится с того же места."
        for try await text in output.fileHandleForReading.bytes.lines {
            guard let line = try? JSONDecoder().decode(Line.self, from: Data(text.utf8)) else { continue }
            switch line.kind {
            case "progress":
                progress = 0.08 + 0.92 * (Double(line.value ?? "") ?? 0)
                details = "\(line.text ?? "") · \(Int(progress * 100)) %"
            case "done": problem = nil
            case "error": problem = line.text
            default: break
            }
        }
        if let problem { throw SetupError("Jarvis установлен, но без Qwen. " + problem) }
    }
}

nonisolated struct SetupError: Error {
    let text: String
    init(_ text: String) { self.text = text }
}
