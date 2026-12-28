import JarvisUI
import SwiftUI

@main struct JarvisApp: App {
    @State private var session = Session()

    init() {
        signal(SIGPIPE, SIG_IGN)
    }

    var body: some Scene {
        Window("Jarvis", id: "main") {
            MainView(session: session)
                .preferredColorScheme(.dark)
                .onAppear { session.connect() }
                .onReceive(NotificationCenter.default.publisher(for: NSApplication.willTerminateNotification)) { _ in
                    session.close()
                }
        }
        .defaultSize(width: 960, height: 680)
        .windowStyle(.hiddenTitleBar)
        .windowResizability(.contentMinSize)
        .commands {
            CommandGroup(replacing: .newItem) {
                Button("Очистить диалог") { session.clear() }.keyboardShortcut("k").disabled(!session.available)
            }
            CommandMenu("Микрофон") {
                Button("Говорить") { session.talk() }.keyboardShortcut("m", modifiers: [.command, .shift])
                Button(session.micOn ? "Выключить микрофон" : "Включить микрофон") { session.setMic(!session.micOn) }
                    .keyboardShortcut("m", modifiers: [.command, .option])
            }
        }
        // Окно можно закрыть, помощник останется в строке меню, как в трее Windows.
        MenuBarExtra {
            TrayMenu(session: session)
        } label: {
            Image(systemName: session.micOn ? "waveform" : "mic.slash")
        }
    }
}

private struct TrayMenu: View {
    let session: Session
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        Button("Открыть Jarvis") {
            openWindow(id: "main")
            NSApp.activate(ignoringOtherApps: true)
        }
        Text(session.title)
        Divider()
        Toggle("Микрофон", isOn: Binding(get: { session.micOn }, set: { session.setMic($0) }))
        if session.speaking { Button("Замолчать") { session.silence() } }
        Divider()
        Button("Выключить Jarvis") { NSApp.terminate(nil) }.keyboardShortcut("q")
    }
}

enum Page: String, CaseIterable {
    case home = "Ассистент", dialog = "Диалог", commands = "Команды", settings = "Настройки"
}

struct MainView: View {
    @Bindable var session: Session
    @State private var page = Page.home
    @State private var mini = false
    @State private var normalFrame: NSRect?
    @State private var window: NSWindow?
    @FocusState private var typing: Bool

    var body: some View {
        VStack(spacing: 0) {
            header
            Group {
                switch mini ? .home : page {
                case .home: home
                case .dialog: DialogPage(session: session)
                case .commands: CommandsPage { session.draft = $0; page = .home; typing = true }
                case .settings: SettingsPage(session: session)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            if mini || page == .home || page == .dialog { composer }
        }
        .frame(minWidth: mini ? 300 : 720, minHeight: mini ? 380 : 540)
        .foregroundStyle(Color.ink)
        .background(Color.surface.ignoresSafeArea())
        .background(WindowReader { window = $0 })
        .onAppear { typing = true }
        .onExitCommand {
            if mini { toggleMini() } else if session.speaking || session.listeningNow { session.interrupt() } else { page = .home }
        }
        .onKeyPress(.init(Character(UnicodeScalar(NSF2FunctionKey)!))) { session.talk(); return .handled }
    }

    private var header: some View {
        ZStack {
            HStack {
                HStack(spacing: 9) {
                    BrandMark(size: 25)
                    Text("Jarvis").font(.system(size: 20, weight: .semibold))
                    if !mini {
                        Button { page = .settings } label: { Signature(compact: true) }
                            .buttonStyle(.plain).padding(.leading, 5).help("Авторы Jarvis")
                    }
                }
                Spacer()
                Button { session.setMic(!session.micOn) } label: {
                    Image(systemName: session.micOn ? "mic" : "mic.slash")
                        .foregroundStyle(session.micOn ? Color.soft : Color.failure)
                }
                .buttonStyle(JarvisButton(.quiet))
                .help(session.micOn ? "Выключить микрофон" : "Включить микрофон")
                .accessibilityLabel(session.micOn ? "Выключить микрофон" : "Включить микрофон")
                Button { toggleMini() } label: {
                    Label(mini ? "Открыть" : "Мини", systemImage: mini ? "arrow.up.left.and.arrow.down.right" : "pip")
                }
                .buttonStyle(JarvisButton(.quiet))
            }
            if !mini {
                HStack(spacing: 6) {
                    ForEach(Page.allCases, id: \.self) { tab in
                        Button { page = tab } label: {
                            Text(tab.rawValue).font(.system(size: 13.5, weight: .semibold))
                                .foregroundStyle(tab == page ? Color.ink : Color.muted)
                                .padding(.horizontal, 12).frame(height: 40)
                                .overlay(alignment: .bottom) {
                                    Rectangle().fill(tab == page ? Color.glow : .clear).frame(height: 2).padding(.horizontal, 10)
                                }
                                .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .accessibilityAddTraits(tab == page ? .isSelected : [])
                    }
                }
            }
        }
        .padding(.horizontal, mini ? 16 : 28).padding(.top, mini ? 24 : 26).padding(.bottom, 6)
    }

    private var home: some View {
        VStack(spacing: 0) {
            Sphere(mode: session.sphere, level: session.level, still: session.stillSphere)
                .frame(maxWidth: 420, maxHeight: 420).padding(.vertical, 6)
            Text(session.title).font(.system(size: mini ? 17 : 24, weight: .semibold)).multilineTextAlignment(.center)
            Text(session.hint).font(.system(size: 13)).foregroundStyle(Color.muted)
                .multilineTextAlignment(.center).lineLimit(2).frame(minHeight: 24)
        }
        .padding(.horizontal, 20)
    }

    private var composer: some View {
        VStack(spacing: 8) {
            if let warning = session.warning {
                HStack(spacing: 10) {
                    Text(warning).font(.system(size: 12.5)).foregroundStyle(Color.failure)
                        .fixedSize(horizontal: false, vertical: true)
                    if session.disconnected { Button("Запустить") { session.connect() }.buttonStyle(JarvisButton(height: 28)) }
                }
            } else if page == .dialog, session.busy {
                Text("Готовлю ответ…").font(.system(size: 12.5)).foregroundStyle(Color.glow)
            }
            HStack(spacing: 10) {
                if !mini { Image(systemName: "keyboard").font(.system(size: 17)).foregroundStyle(Color.muted).padding(.leading, 18) }
                TextField(mini ? "Команда" : "Введите команду", text: $session.draft)
                    .textFieldStyle(.plain).font(.system(size: 15.5)).focused($typing)
                    .padding(.leading, mini ? 16 : 0)
                    .onSubmit(send)
                    .onKeyPress(.upArrow) {
                        guard session.draft.isEmpty, let last = session.lastTyped else { return .ignored }
                        session.draft = last
                        return .handled
                    }
                Group {
                    if session.draft.trimmingCharacters(in: .whitespaces).isEmpty {
                        Button { session.talk() } label: { Label("F2", systemImage: "mic.fill") }
                            .help("Сказать команду без имени (F2)").accessibilityLabel("Говорить")
                    } else {
                        Button(action: send) { Label(mini ? "Ввод" : "Отправить", systemImage: "arrow.up") }
                    }
                }
                .buttonStyle(JarvisButton(.primary, height: 44)).disabled(!session.available).padding(8)
            }
            .background(Color.field, in: RoundedRectangle(cornerRadius: 16))
            .overlay(RoundedRectangle(cornerRadius: 16).stroke(typing ? Color.glow : Color.border))
        }
        .frame(maxWidth: 640)
        .padding(.horizontal, mini ? 14 : 28).padding(.top, 12).padding(.bottom, mini ? 14 : 28)
    }

    private func send() {
        let text = session.draft
        guard session.available, !text.trimmingCharacters(in: .whitespaces).isEmpty else { return }
        session.send(text)
        if !mini { page = .dialog }
        typing = true
    }

    /// Маленькое окно поверх остальных.
    private func toggleMini() {
        mini.toggle()
        guard let window else { return }
        window.level = mini ? .floating : .normal
        if mini {
            normalFrame = window.frame
            let top = window.frame.maxY
            window.setFrame(NSRect(x: window.frame.minX, y: top - 430, width: 344, height: 430), display: true, animate: true)
        } else if let normalFrame {
            window.setFrame(normalFrame, display: true, animate: true)
        }
    }
}

/// Доступ к окну AppKit: SwiftUI не умеет держать окно поверх других в macOS 14.
private struct WindowReader: NSViewRepresentable {
    let found: (NSWindow?) -> Void

    func makeNSView(context: Context) -> NSView {
        let view = NSView()
        DispatchQueue.main.async { found(view.window) }
        return view
    }

    func updateNSView(_ view: NSView, context: Context) {}
}
