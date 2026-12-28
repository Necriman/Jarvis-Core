import SwiftUI

/// Те же цвета, что в desktop_theme.py у версии для Windows.
public extension Color {
    static let surface = Color(hex: 0x0A0C0F)
    static let field = Color(hex: 0x15181D)
    static let control = Color(hex: 0x20242A)
    static let hover = Color(hex: 0x2B3038)
    static let border = Color(hex: 0x343941)
    static let line = Color(hex: 0x22262C)
    static let ink = Color(hex: 0xF3F5F8)
    static let soft = Color(hex: 0xC7CBD2)
    static let muted = Color(hex: 0x989FA9)
    static let glow = Color(hex: 0x92C9FF)
    static let failure = Color(hex: 0xFFA59C)

    init(hex: UInt32) {
        self.init(.sRGB, red: Double(hex >> 16 & 255)/255, green: Double(hex >> 8 & 255)/255, blue: Double(hex & 255)/255)
    }
}

/// Логотип: четыре полоски разной высоты.
public struct BrandMark: View {
    private let size: CGFloat
    public init(size: CGFloat = 26) { self.size = size }

    public var body: some View {
        Canvas { canvas, area in
            let k = area.width / 24
            for (x, top, bottom) in [(1.2, 9.0, 16.0), (7.2, 4, 21), (13.2, 1, 18), (19.2, 6, 13)] {
                let bar = CGRect(x: x*k, y: top*k, width: 3.6*k, height: (bottom - top)*k)
                canvas.fill(Path(roundedRect: bar, cornerRadius: 1.8*k), with: .color(.ink))
            }
        }
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }
}

public struct Founder: Identifiable, Sendable {
    public let id: String
    let letter: String, role: String
    let light: Color, dark: Color, inside: Color

    public static let all = [
        Founder(id: "@tonnelbusiness", letter: "T", role: "Founder",
                light: Color(hex: 0x78BEFF), dark: Color(hex: 0x3A5CEB), inside: Color(hex: 0x17224D)),
        Founder(id: "@ibodullosafarovv", letter: "I", role: "Co-founder",
                light: Color(hex: 0xBEA0FF), dark: Color(hex: 0x7046E1), inside: Color(hex: 0x271C4A))
    ]
}

/// Кольцо с инициалом.
public struct Coin: View {
    private let person: Founder
    private let size: CGFloat
    public init(_ person: Founder, size: CGFloat) { self.person = person; self.size = size }

    public var body: some View {
        Text(person.letter).font(.system(size: size*0.48, weight: .semibold)).foregroundStyle(Color.ink)
            .frame(width: size, height: size)
            .background {
                Circle().fill(LinearGradient(colors: [person.light, person.dark], startPoint: .topLeading, endPoint: .bottomTrailing))
                Circle().fill(person.inside).padding(max(1, size*0.06))
            }
    }
}

/// Подпись двух основателей: короткая (два сцепленных кольца) и полная, с никами и ролями.
public struct Signature: View {
    private let compact: Bool
    public init(compact: Bool = false) { self.compact = compact }

    public var body: some View {
        if compact {
            HStack(spacing: -6) {
                ForEach(Founder.all) { person in
                    Coin(person, size: 20).padding(1.5).background(Color.surface, in: Circle())
                }
            }
            .accessibilityElement().accessibilityLabel("Авторы: @tonnelbusiness и @ibodullosafarovv")
        } else {
            HStack(spacing: 26) {
                ForEach(Array(Founder.all.enumerated()), id: \.element.id) { index, person in
                    if index > 0 { Rectangle().fill(Color.border).frame(width: 1, height: 26) }
                    HStack(spacing: 11) {
                        Coin(person, size: 34)
                        VStack(alignment: .leading, spacing: 1) {
                            Text(person.id).font(.system(size: 13, weight: .semibold)).foregroundStyle(Color.ink)
                            Text(person.role).font(.system(size: 11)).foregroundStyle(Color.muted)
                        }
                    }
                }
            }
            .fixedSize()
        }
    }
}

public struct JarvisButton: ButtonStyle {
    public enum Kind { case primary, neutral, quiet }
    private let kind: Kind
    private let height: CGFloat
    @Environment(\.isEnabled) private var enabled

    public init(_ kind: Kind = .neutral, height: CGFloat = 40) { self.kind = kind; self.height = height }

    public func makeBody(configuration: Configuration) -> some View {
        Face(configuration: configuration, kind: kind, height: height, enabled: enabled)
    }

    private struct Face: View {
        let configuration: Configuration
        let kind: Kind
        let height: CGFloat
        let enabled: Bool
        @State private var over = false

        private var fill: Color {
            guard enabled else { return kind == .quiet ? .clear : .field }
            let active = over || configuration.isPressed
            switch kind {
            case .primary: return active ? Color(hex: 0xDAE7F7) : .ink
            case .neutral: return active ? .hover : .control
            case .quiet: return active ? .field : .clear
            }
        }

        var body: some View {
            configuration.label
                .font(.system(size: 13.5, weight: .semibold))
                .foregroundStyle(!enabled ? Color.muted : kind == .primary ? Color.surface : kind == .quiet ? Color.soft : Color.ink)
                .padding(.horizontal, 14).frame(height: height)
                .background(fill, in: RoundedRectangle(cornerRadius: 9))
                .contentShape(Rectangle())
                .onHover { over = $0 }
        }
    }
}

public struct JarvisSwitch: ToggleStyle {
    public init() {}

    public func makeBody(configuration: Configuration) -> some View {
        Button { configuration.isOn.toggle() } label: {
            HStack {
                configuration.label.font(.system(size: 14.5)).foregroundStyle(Color.soft)
                Spacer()
                Capsule().fill(configuration.isOn ? Color.glow : Color.border).frame(width: 42, height: 23)
                    .overlay(alignment: configuration.isOn ? .trailing : .leading) {
                        Circle().fill(configuration.isOn ? Color.surface : Color.ink).padding(3)
                    }
                    .animation(.easeOut(duration: 0.13), value: configuration.isOn)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityRepresentation { Toggle(isOn: configuration.$isOn) { configuration.label } }
    }
}
