import AVFoundation
import JarvisUI
import ServiceManagement
import SwiftUI

struct DialogPage: View {
    let session: Session
    @State private var query = ""
    @State private var searching = false
    @FocusState private var inSearch: Bool

    private var shown: [Message] {
        let words = query.trimmingCharacters(in: .whitespaces)
        return words.isEmpty ? session.messages : session.messages.filter { $0.text.localizedCaseInsensitiveContains(words) }
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 8) {
                Text("История диалога").font(.system(size: 22, weight: .semibold))
                Spacer()
                Button { searching.toggle(); query = ""; inSearch = searching } label: { Label("Поиск", systemImage: "magnifyingglass") }
                    .keyboardShortcut("f")
                Button(action: export) { Label("Сохранить", systemImage: "square.and.arrow.down") }
                    .disabled(session.messages.isEmpty)
            }
            .buttonStyle(JarvisButton(.quiet)).padding(.vertical, 10)
            Rectangle().fill(Color.line).frame(height: 1)
            if searching {
                TextField("Найти в диалоге", text: $query).textFieldStyle(.plain).focused($inSearch)
                    .padding(11).background(Color.field, in: RoundedRectangle(cornerRadius: 9)).padding(.top, 10)
            }
            if shown.isEmpty {
                Text(query.isEmpty ? "Здесь появятся ваши команды и ответы." : "Ничего не нашлось.")
                    .foregroundStyle(Color.muted).frame(maxHeight: .infinity)
            } else { transcript }
        }
        .frame(maxWidth: 680).padding(.horizontal, 28)
    }

    private var transcript: some View {
        ScrollViewReader { reader in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 18) {
                    ForEach(shown) { message in
                        VStack(alignment: .leading, spacing: 4) {
                            HStack(spacing: 7) {
                                Text(message.author).font(.system(size: 12.5, weight: .semibold))
                                    .foregroundStyle(message.role == .user ? Color.soft : Color.glow)
                                Text(message.time, format: .dateTime.hour().minute())
                                    .font(.system(size: 11.5)).foregroundStyle(Color.muted)
                                if message.voice { Image(systemName: "mic").font(.system(size: 10)).foregroundStyle(Color.muted) }
                            }
                            Text(message.text).font(.system(size: 15)).lineSpacing(3).textSelection(.enabled)
                        }
                        .id(message.id)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading).padding(.vertical, 16)
            }
            .onChange(of: session.messages.last?.id, initial: true) {
                if let last = shown.last { reader.scrollTo(last.id, anchor: .bottom) }
            }
        }
    }

    private func export() {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = "Диалог с Jarvis.md"
        guard panel.runModal() == .OK, let url = panel.url else { return }
        let text = session.messages.map { "**\($0.author)** · \($0.time.formatted(date: .abbreviated, time: .shortened))\n\n\($0.text)" }
        do { try text.joined(separator: "\n\n---\n\n").write(to: url, atomically: true, encoding: .utf8) }
        catch { session.warning = "Не удалось сохранить диалог." }
    }
}

struct CommandsPage: View {
    let pick: (String) -> Void
    @State private var own = UserDefaults.standard.stringArray(forKey: "favoriteCommands") ?? []
    @State private var draft = ""

    private static let presets = [
        ("clock", "Который час?"), ("timer", "Поставь таймер на пять минут"), ("checklist", "Мои задачи"),
        ("calendar", "Планы на сегодня"), ("bell", "Напомни через час размяться"), ("square.grid.2x2", "Открой калькулятор"),
        ("folder", "Открой загрузки"), ("globe", "Открой ютуб"), ("play.rectangle", "Включи видео про космос"),
        ("pause", "Поставь на паузу"), ("speaker.wave.2", "Сделай громкость 30"), ("sun.max", "Сделай ярче"),
        ("text.viewfinder", "Прочитай экран"), ("eye", "Что у меня на экране?"), ("camera", "Сделай скриншот"),
        ("battery.75percent", "Сколько заряда"), ("macwindow.on.rectangle", "Сверни все окна"), ("mic.slash", "Не слушай час")
    ]

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                Text("Быстрые команды").font(.system(size: 22, weight: .semibold))
                HStack(spacing: 8) {
                    TextField("Своя фраза", text: $draft).textFieldStyle(.plain).onSubmit(add)
                        .padding(.horizontal, 13).frame(height: 42).background(Color.field, in: RoundedRectangle(cornerRadius: 9))
                    Button("Добавить", action: add).buttonStyle(JarvisButton(.primary, height: 42))
                        .disabled(draft.trimmingCharacters(in: .whitespaces).isEmpty)
                }
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 270), spacing: 10)], spacing: 10) {
                    ForEach(own, id: \.self) { text in
                        card("bookmark", text)
                            .contextMenu { Button("Удалить") { own.removeAll { $0 == text }; save() } }
                    }
                    ForEach(Self.presets, id: \.1) { card($0.0, $0.1) }
                }
            }
            .frame(maxWidth: 680).padding(.horizontal, 28).padding(.vertical, 14)
            .frame(maxWidth: .infinity)
        }
    }

    private func card(_ symbol: String, _ text: String) -> some View {
        Button { pick(text) } label: {
            HStack(spacing: 11) {
                Image(systemName: symbol).font(.system(size: 15)).foregroundStyle(Color.glow).frame(width: 21)
                Text(text).lineLimit(1)
                Spacer(minLength: 0)
            }
        }
        .buttonStyle(JarvisButton(.neutral, height: 46))
    }

    private func add() {
        let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, text.count <= 200, !own.contains(text) else { return }
        own.insert(text, at: 0)
        draft = ""
        save()
    }

    private func save() { UserDefaults.standard.set(own, forKey: "favoriteCommands") }
}

struct SettingsPage: View {
    @Bindable var session: Session
    @State private var botToken = ""
    @State private var atLogin = SMAppService.mainApp.status == .enabled

    private static let voices = AVSpeechSynthesisVoice.speechVoices().filter { $0.language == "ru-RU" }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                Text("Голос и интерфейс").font(.system(size: 22, weight: .semibold)).padding(.bottom, 14)
                HStack(spacing: 10) {
                    Picker("Голос", selection: $session.voice) {
                        Text("Голос системы").tag("")
                        ForEach(Self.voices, id: \.identifier) { Text($0.name).tag($0.identifier) }
                    }
                    .labelsHidden()
                    Button { session.preview() } label: { Label("Прослушать", systemImage: "play.fill") }.buttonStyle(JarvisButton())
                }
                Text("Более живые русские голоса загружаются в «Системные настройки → Универсальный доступ → Устный контент».")
                    .font(.system(size: 12)).foregroundStyle(Color.muted).padding(.top, 7).padding(.bottom, 20)
                row { Toggle("Слушать имя «Джарвис»", isOn: Binding(get: { session.micOn }, set: { session.setMic($0) })) }
                row {
                    HStack {
                        Text("Чаще всего говорю").font(.system(size: 14.5)).foregroundStyle(Color.soft)
                        Spacer()
                        Picker("Чаще всего говорю", selection: $session.language) {
                            ForEach(Language.allCases, id: \.self) { Text($0.title).tag($0) }
                        }
                        .labelsHidden().frame(width: 160)
                    }
                }
                row { Toggle("Озвучивать ответы на текстовые команды", isOn: $session.readReplies) }
                row { Toggle("Уменьшить движение", isOn: $session.stillSphere) }
                row {
                    Toggle("Запускать при входе в систему", isOn: Binding(get: { atLogin }, set: { on in
                        do { if on { try SMAppService.mainApp.register() } else { try SMAppService.mainApp.unregister() } }
                        catch { session.warning = "Не удалось изменить автозапуск. Перенесите Jarvis в «Программы»." }
                        atLogin = SMAppService.mainApp.status == .enabled
                    }))
                }
                VStack(alignment: .leading, spacing: 10) {
                    Text("Подключения").font(.system(size: 18, weight: .semibold))
                    Button("Свой ИИ, коннекторы и сценарии") { session.bot("hub") }
                        .buttonStyle(JarvisButton(.primary, height: 42))
                        .disabled(session.botBusy || !session.ready)
                    Text("Откроется в браузере. Там можно подключить ИИ по своему ключу, календарь, умный дом и создать свои команды.")
                        .font(.system(size: 13)).foregroundStyle(Color.muted)
                    Divider()
                    Link("Открыть Chrome Remote Desktop", destination: URL(string: "https://remotedesktop.google.com/access")!)
                    Text("Включите доступ на этом Mac, задайте PIN и войдите на телефоне в тот же аккаунт Google.")
                        .font(.system(size: 13)).foregroundStyle(Color.muted)
                    Divider()
                    Link("Создать личного бота в @BotFather", destination: URL(string: "https://t.me/BotFather")!)
                    Text("Создайте отдельного бота через /newbot. После привязки владелец сможет читать экран и управлять этим Mac.")
                        .font(.system(size: 13)).foregroundStyle(Color.muted)
                    SecureField("Токен бота", text: $botToken)
                    HStack {
                        Button("Подключить") { session.bot("connect", token: botToken); botToken = "" }
                            .disabled(botToken.isEmpty)
                        Button("Проверить") { session.bot("status") }
                        Button("Отключить") { session.bot("disconnect"); botToken = "" }
                        if session.botBusy { ProgressView().controlSize(.small) }
                    }
                    .disabled(session.botBusy || !session.ready)
                    Text(session.botStatus).textSelection(.enabled).font(.system(size: 13))
                }
                .padding(.top, 22)
                .task(id: session.ready) { if session.ready { session.bot("status") } }
                .onDisappear { botToken = "" }
                HStack(spacing: 18) {
                    ForEach([("F2", "Говорить"), ("⌥⌘M", "Микрофон"), ("⌘F", "Поиск"), ("⌘K", "Очистить")], id: \.0) { keys, action in
                        Text(keys).font(.system(size: 12, weight: .semibold)).foregroundStyle(Color.soft)
                            .padding(.horizontal, 8).padding(.vertical, 4).background(Color.field, in: RoundedRectangle(cornerRadius: 5))
                        Text(action).font(.system(size: 12)).foregroundStyle(Color.muted).padding(.leading, -10)
                    }
                }
                .frame(maxWidth: .infinity).padding(.top, 34)
                Signature().frame(maxWidth: .infinity).padding(.top, 24).padding(.bottom, 14)
            }
            .toggleStyle(JarvisSwitch())
            .frame(maxWidth: 680).padding(.horizontal, 28).padding(.top, 14)
            .frame(maxWidth: .infinity)
        }
    }

    private func row(@ViewBuilder _ content: () -> some View) -> some View {
        VStack(spacing: 0) {
            Rectangle().fill(Color.line).frame(height: 1)
            content().frame(height: 52)
        }
    }
}
