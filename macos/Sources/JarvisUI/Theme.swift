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

/// Значок Jarvis: тот же рисунок, что в desktop/make_icon.py.
public struct BrandMark: View {
    private let size: CGFloat
    public init(size: CGFloat = 30) { self.size = size }

    public var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: size*0.27)
                .fill(LinearGradient(colors: [Color(hex: 0x7EBEFF), Color(hex: 0x704EEB)], startPoint: .top, endPoint: .bottom))
            RoundedRectangle(cornerRadius: size*0.25)
                .fill(LinearGradient(colors: [Color(hex: 0x1E2C58), Color(hex: 0x0D0E20)], startPoint: .top, endPoint: .bottom))
                .overlay {
                    RadialGradient(colors: [Color(hex: 0x4682FF).opacity(0.55), .clear], center: .center, startRadius: 0, endRadius: size*0.5)
                        .clipShape(RoundedRectangle(cornerRadius: size*0.25))
                }
                .padding(max(1, size/42))
            Canvas { canvas, area in
                let k = area.width / 24
                for (x, top, bottom) in [(1.2, 9.0, 16.0), (7.2, 4, 21), (13.2, 1, 18), (19.2, 6, 13)] {
                    let bar = CGRect(x: x*k, y: top*k, width: 3.6*k, height: (bottom - top)*k)
                    canvas.fill(Path(roundedRect: bar, cornerRadius: 1.8*k),
                                with: .linearGradient(Gradient(colors: [.white, Color(hex: 0xBCD6FF)]),
                                                      startPoint: CGPoint(x: 0, y: 0), endPoint: CGPoint(x: 0, y: area.height)))
                }
            }
            .frame(width: size*0.68, height: size*0.68)
        }
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }
}

/// Подпись двух основателей: ники и роли по сторонам от значка (или от тонкой черты, если значок уже рядом).
public struct Signature: View {
    private let mark: Bool
    public init(mark: Bool = true) { self.mark = mark }

    public var body: some View {
        HStack(spacing: mark ? 18 : 14) {
            person("@tonnelbusiness", "Founder", .trailing)
            if mark { BrandMark(size: 42) } else { Rectangle().fill(Color.border).frame(width: 1, height: 26) }
            person("@ibodullosafarovv", "Co-founder", .leading)
        }
        .fixedSize()
    }

    private func person(_ name: String, _ role: String, _ side: HorizontalAlignment) -> some View {
        VStack(alignment: side, spacing: 1) {
            Text(name).font(.system(size: 13, weight: .semibold)).foregroundStyle(Color.ink)
            Text(role).font(.system(size: 11)).foregroundStyle(Color.muted)
        }
        .frame(width: mark ? 130 : nil, alignment: side == .trailing ? .trailing : .leading)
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
