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
                .onDisappear { session.close(); NSApplication.shared.terminate(nil) }
        }
        .defaultSize(width: 820, height: 620)
        .windowStyle(.hiddenTitleBar)
        .windowResizability(.contentMinSize)
        .commands {
            CommandGroup(replacing: .newItem) {
                Button("Clear Conversation") { session.clear() }
                    .keyboardShortcut("k")
                    .disabled(!session.available)
            }
        }
    }
}

struct MainView: View {
    @Bindable var session: Session
    @FocusState private var focused: Bool
    private var ru: Bool { session.ru }

    var body: some View {
        VStack(spacing: 0) {
            header
            if session.messages.isEmpty { welcome }
            else { conversation }
            controls
        }
        .padding(.horizontal, 26)
        .padding(.bottom, 19)
        .frame(minWidth: 615, minHeight: 525)
        .foregroundStyle(.white)
        .background {
            Color.night.overlay(
                RadialGradient(colors: [.horizon.opacity(0.135), .clear], center: .init(x: 0.5, y: 0.35),
                               startRadius: 5, endRadius: 440)
            ).ignoresSafeArea()
        }
        .onAppear { focused = true }
        .onChange(of: session.ready) { focused = true }
        .onExitCommand {
            if session.handsFree { session.toggleWake() }
            session.stopListening()
            session.silence()
        }
    }

    private var header: some View {
        HStack(spacing: 16) {
            Text("JARVIS").font(.system(size: 15, weight: .semibold)).tracking(3.5)
            HStack(spacing: 6) {
                Circle().fill(session.disconnected ? Color.orange : Color.ice).frame(width: 6, height: 6)
                Text(session.status).font(.callout)
            }.foregroundStyle(Color.ice)
            Spacer()
            Picker("Voice language", selection: $session.language) {
                ForEach(Language.allCases, id: \.self) { Text($0.rawValue).tag($0) }
            }
            .labelsHidden().pickerStyle(.segmented).frame(width: 89)
            .help(ru ? "Язык интерфейса и микрофона" : "Interface and microphone language")
            icon(session.readReplies ? "speaker.wave.2.fill" : "speaker.slash",
                 ru ? "Озвучивать текстовые ответы" : "Speak replies to typed commands",
                 on: session.readReplies) { session.readReplies.toggle() }
            icon("checklist", ru ? "Задачи и таймеры" : "Tasks and timers", on: session.showPlan) {
                session.showPlan.toggle()
            }
            .popover(isPresented: $session.showPlan, arrowEdge: .bottom) { plan }
            icon("square.and.pencil", ru ? "Очистить диалог" : "Clear conversation (⌘K)") { session.clear() }
                .disabled(!session.available || session.messages.isEmpty)
        }
        .padding(.vertical, 13)
    }

    private func icon(_ symbol: String, _ label: String, on: Bool = false, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol).font(.system(size: 16, weight: .medium))
                .foregroundStyle(on ? Color.ice : .white.opacity(0.78)).frame(width: 24, height: 26)
                .contentShape(Rectangle())
        }.buttonStyle(.plain).accessibilityLabel(label).help(label)
    }

    private var welcome: some View {
        VStack(spacing: 0) {
            Spacer(minLength: 0)
            Orb(active: session.listening || session.busy).frame(maxWidth: 290, maxHeight: 290)
                .aspectRatio(1, contentMode: .fit)
            Text(session.listening ? session.status : (ru ? "Чем могу помочь?" : "How can I help?"))
                .font(.system(size: 30, weight: .medium, design: .rounded))
            HStack(spacing: 10) {
                suggestion("clock", ru ? "Который час?" : "What time is it?")
                suggestion("timer", ru ? "Таймер на 5 минут" : "5 minute timer", command: ru ? nil : "Set a timer for 5 minutes")
                suggestion("battery.75percent", ru ? "Заряд батареи" : "Battery status")
            }
            .padding(.top, 20)
            Spacer(minLength: 15)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    private func suggestion(_ symbol: String, _ title: String, command: String? = nil) -> some View {
        Button { session.send(command ?? title); focused = true } label: {
            HStack(spacing: 7) {
                Image(systemName: symbol).foregroundStyle(Color.ice)
                Text(title).font(.system(size: 13, weight: .medium))
            }
            .padding(.horizontal, 13).padding(.vertical, 9)
            .background(.white.opacity(0.045), in: Capsule())
            .overlay(Capsule().stroke(.white.opacity(0.13)))
        }
        .buttonStyle(.plain).disabled(!session.available)
    }

    private var conversation: some View {
        ScrollViewReader { reader in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 20) {
                    ForEach(session.messages) { message in
                        if message.role == .user {
                            Text(message.text).textSelection(.enabled)
                                .padding(.horizontal, 16).padding(.vertical, 11)
                                .background(Color.horizon.opacity(0.23), in: RoundedRectangle(cornerRadius: 18))
                                .padding(.leading, 60).frame(maxWidth: .infinity, alignment: .trailing)
                        } else {
                            HStack(alignment: .top, spacing: 12) {
                                Image(systemName: message.role == .alarm ? "bell.fill" : "waveform.circle.fill")
                                    .font(.title2).foregroundStyle(message.role == .alarm ? .orange : Color.ice)
                                Text(message.text).textSelection(.enabled).lineSpacing(4).padding(.top, 2)
                            }.padding(.trailing, 34)
                        }
                    }
                    if session.busy {
                        HStack { ProgressView().controlSize(.small); Text(session.status).foregroundStyle(.secondary) }
                    }
                    Color.clear.frame(height: 1).id("bottom")
                }
                .padding(.horizontal, 10).padding(.vertical, 20)
                .font(.system(size: 16))
            }
            .onChange(of: session.messages.last?.id, initial: true) { reader.scrollTo("bottom", anchor: .bottom) }
            .onChange(of: session.busy) { reader.scrollTo("bottom", anchor: .bottom) }
        }
    }

    private var controls: some View {
        VStack(spacing: 12) {
            if let warning = session.warning {
                HStack {
                    Text(warning).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
                    Spacer()
                    if session.disconnected { Button("Reconnect") { session.connect() } }
                    else { icon("xmark", "Dismiss") { session.warning = nil } }
                }
            }
            if !session.partial.isEmpty { Text(session.partial).foregroundStyle(Color.ice).lineLimit(2) }
            HStack(spacing: 12) {
                Button { session.toggleMic() } label: {
                    Image(systemName: session.listening ? "stop.fill" : "mic.fill")
                        .font(.system(size: 18, weight: .medium)).frame(width: 38, height: 38)
                        .foregroundStyle(session.listening ? Color.night : Color.ice)
                        .background(session.listening ? Color.ice : .ice.opacity(0.11), in: Circle())
                }
                .buttonStyle(.plain).keyboardShortcut("m", modifiers: [.command, .shift])
                .disabled(!session.available)
                .accessibilityLabel(session.listening ? "Stop listening" : "Microphone")
                .help(ru ? "Микрофон (⇧⌘M)" : "Speak a command (⇧⌘M)")
                TextField(ru ? "Введите команду…" : "Type a command…", text: $session.draft)
                    .textFieldStyle(.plain).font(.system(size: 16)).focused($focused)
                    .onSubmit { session.send(session.draft) }
                Button { session.send(session.draft); focused = true } label: {
                    Image(systemName: "arrow.up").font(.system(size: 17, weight: .bold))
                        .frame(width: 36, height: 36)
                        .foregroundStyle(Color.night).background(Color.ice, in: Circle())
                }
                .accessibilityLabel(ru ? "Отправить" : "Send command").buttonStyle(.plain)
                .disabled(!session.available || session.draft.trimmingCharacters(in: .whitespaces).isEmpty)
            }
            .padding(10)
            .background(.white.opacity(0.062), in: RoundedRectangle(cornerRadius: 23))
            .overlay(RoundedRectangle(cornerRadius: 23).stroke(Color.ice.opacity(focused || session.listening ? 0.46 : 0.21)))
            HStack(spacing: 8) {
                Toggle(ru ? "Слушать «Джарвис»" : "Listen for “Jarvis”", isOn: Binding(
                    get: { session.handsFree }, set: { _ in session.toggleWake() }))
                    .toggleStyle(.switch).controlSize(.small).disabled(!session.ready)
                    .help(ru ? "Микрофон остаётся включённым" : "Keeps the microphone on between commands")
                if session.speaking { Button(ru ? "Стоп" : "Stop speaking") { session.silence() } }
                Spacer()
                Button { session.send(ru ? "Помощь" : "Help") } label: {
                    Label(ru ? "Команды" : "Commands", systemImage: "questionmark.circle")
                }
                .disabled(!session.available).buttonStyle(.plain)
            }
            .font(.system(size: 12)).foregroundStyle(.white.opacity(0.76)).padding(.horizontal, 7)
        }
        .frame(maxWidth: 760)
    }

    private var plan: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                Text(ru ? "Задачи" : "Tasks").font(.headline)
                if session.tasks.isEmpty { Text(ru ? "Задач пока нет" : "No tasks yet").foregroundStyle(.secondary) }
                ForEach(Array(session.tasks.enumerated()), id: \.offset) { index, task in
                    Button {
                        session.send(ru ? "Заверши задачу \(index+1)" : "Complete task \(index+1)")
                    } label: { Label(task, systemImage: "circle").multilineTextAlignment(.leading) }
                    .buttonStyle(.plain).disabled(!session.available).help(ru ? "Завершить" : "Complete task")
                }
                Divider()
                Text(ru ? "Таймеры" : "Timers").font(.headline)
                if session.timers.isEmpty { Text(ru ? "Таймеров нет" : "No active timers").foregroundStyle(.secondary) }
                ForEach(Array(session.timers.enumerated()), id: \.offset) { index, timer in
                    HStack {
                        Text(timer.label).lineLimit(2)
                        Spacer()
                        Text(timer.date, style: .timer).monospacedDigit()
                        icon("xmark.circle", "Cancel timer") {
                            session.send(ru ? "Отмени таймер номер \(index+1)" : "Cancel timer \(index+1)")
                        }.disabled(!session.available)
                    }
                }
                Text(ru ? "Для сигналов оставьте Jarvis открытым." : "Keep Jarvis open for alerts.")
                    .font(.caption).foregroundStyle(.secondary)
            }.frame(maxWidth: .infinity, alignment: .leading).padding(18)
        }.frame(width: 306, height: 255).preferredColorScheme(.dark)
    }
}
