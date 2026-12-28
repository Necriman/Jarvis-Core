import SwiftUI

extension Color {
    static let ice = Color(red: 0.43, green: 0.88, blue: 1)
    static let horizon = Color(red: 0.36, green: 0.52, blue: 0.99)
    static let night = Color(red: 0.028, green: 0.048, blue: 0.095)
}

// Layered polar contours give the original Jarvis ring depth without a video asset.
struct Orb: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    var active: Bool
    var body: some View {
        TimelineView(.animation(minimumInterval: active ? 1/24 : 1/12, paused: reduceMotion)) { context in
            let time = reduceMotion ? 0 : context.date.timeIntervalSinceReferenceDate
            Canvas { canvas, size in
                let center = CGPoint(x: size.width / 2, y: size.height / 2)
                let r = min(size.width, size.height) * 0.333
                let phase = time * 0.62
                let power = active ? 1.65 : 1.0
                let gradient = Gradient(colors: [.ice, .horizon, .cyan, .ice])
                let light = GraphicsContext.Shading.conicGradient(gradient, center: center, angle: .radians(phase * 0.3))
                let glow = Path(ellipseIn: CGRect(x: center.x-r*1.5, y: center.y-r*1.5, width: r*3, height: r*3))
                canvas.fill(glow, with: .radialGradient(Gradient(colors: [.ice.opacity(0.03), .horizon.opacity(0.23), .clear]),
                                                        center: center, startRadius: r*0.46, endRadius: r*1.5))
                for band in 0..<28 {
                    var path = Path()
                    let b = Double(band)/27
                    for step in 0...180 {
                        let a = Double(step) * .pi / 90
                        let wave = 0.094 * sin(3*a + 4*b + phase) + 0.053 * cos(5*a - 5*b - phase)
                        let fine = 0.018 * cos(11*a + phase*2 + b * 9)
                        let radius = r * (0.87 + b*0.25 + power*(wave + fine))
                        let point = CGPoint(x: center.x + radius*cos(a), y: center.y + radius*sin(a))
                        if step == 0 { path.move(to: point) } else { path.addLine(to: point) }
                    }
                    canvas.opacity = band % 6 == 0 ? 0.86 : 0.42
                    if band.isMultiple(of: 3) {
                        canvas.stroke(path, with: light, style: StrokeStyle(lineWidth: 1.75, lineCap: .round, dash: [0.15, 3.8]))
                    } else { canvas.stroke(path, with: light, lineWidth: 0.62) }
                }
                for n in 0..<19 {
                    let x = Double(n - 9)
                    let envelope = exp(-x*x*0.03)
                    let amplitude = active ? abs(sin(x*0.48+phase*6)) : abs(sin(x*0.51+phase))
                    let h = 2 + envelope * r * (active ? 0.53 : 0.28) * (0.25 + amplitude)
                    let bar = CGRect(x: center.x + x*r*0.045 - 1, y: center.y - h/2, width: 2, height: h)
                    canvas.opacity = 0.55 + envelope*0.45
                    canvas.fill(Path(roundedRect: bar, cornerRadius: 1), with: .color(.ice))
                }
            }
        }
        .accessibilityHidden(true)
    }
}
