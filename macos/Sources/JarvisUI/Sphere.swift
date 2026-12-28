import CoreGraphics
import Foundation
import SwiftUI

/// Кольцо из частиц, как в desktop_core_view.py: гофрированный тор, свет копится по пикселям, цвет берётся из палитры.
nonisolated final class SphereRenderer {
    private let count: Int
    // База, синус и косинус для каждой координаты: в кадре остаются только умножения.
    private var base: [SIMD3<Float>], sine: [SIMD3<Float>], cosine: [SIMD3<Float>]
    private var grain: [Float]
    private static let palette: [SIMD3<Float>] = {
        let colors: [SIMD3<Float>] = [[10, 12, 15], [15, 24, 42], [32, 66, 117], [65, 126, 213], [110, 185, 251],
                                      [170, 221, 255], [222, 241, 255], [249, 254, 255]]
        let stops: [Float] = [0, 3, 13, 28, 56, 90, 154, 255]
        return (0..<256).map { value in
            let v = Float(value)
            let i = max(1, stops.firstIndex { v <= $0 } ?? 7)
            let k = (v - stops[i-1]) / (stops[i] - stops[i-1])
            return colors[i-1] + (colors[i] - colors[i-1]) * k
        }
    }()

    init(count: Int = 120_000) {
        self.count = count
        var seed: UInt64 = 8413
        func random() -> Float {  // SplitMix64: рисунок частиц одинаков при каждом запуске
            seed &+= 0x9E3779B97F4A7C15
            var z = seed
            z = (z ^ (z >> 30)) &* 0xBF58476D1CE4E5B9
            z = (z ^ (z >> 27)) &* 0x94D049BB133111EB
            return Float((z ^ (z >> 31)) >> 40) / Float(1 << 24)
        }
        func normal() -> Float { sqrt(-2 * log(max(1e-7, random()))) * cos(2 * .pi * random()) }

        base = []; sine = []; cosine = []; grain = []
        base.reserveCapacity(count); sine.reserveCapacity(count); cosine.reserveCapacity(count); grain.reserveCapacity(count)
        for _ in 0..<count {
            let u: Float = random() * 2 * .pi
            let v: Float = (floor(random() * 94) + normal() * 0.055) * (2 * .pi / 94)
            let g = random()
            let radius: Float = 0.69 + 0.225 * cos(v) + normal() * (0.0006 + 0.037 * pow(g, 12))
            let a: Float = 2*u + 2*v + 0.4*sin(3*u)
            let b: Float = 2*u + 1.5*cos(v)
            func project(_ r: Float, _ z: Float) -> SIMD3<Float> {
                let height: Float = r * sin(u)
                let x: Float = r * cos(u)
                let y: Float = height * 0.883 + z * 0.47
                let depth: Float = z * 0.883 - height * 0.47
                return SIMD3<Float>(x * 0.866 + y * 0.5, y * 0.866 - x * 0.5, depth)
            }
            base.append(project(radius, 0.41 * sin(v)))
            sine.append(project(0.08 * cos(a), 0.25 * cos(b)))
            cosine.append(project(0.08 * sin(a), 0.25 * sin(b)))
            grain.append(0.6 + g * 0.5)
        }
    }

    func image(size: Int, phase: Double, level: Double, yaw: Double, pitch: Double) -> CGImage? {
        let size = max(16, size)
        let l = Float(level)
        let s = Float(sin(phase)) * (1 + 0.38*l), c = Float(cos(phase)) * (1 + 0.38*l)
        let (cy, sy, cp, sp) = (Float(cos(yaw)), Float(sin(yaw)), Float(cos(pitch)), Float(sin(pitch)))
        let diameter = Float(size)
        let scale = diameter * (0.418 + 0.012*l), shift = diameter * 0.035 * max(0, cy*cp)
        let gain: Float = min(7, pow(diameter/480, 1.7)) * (12 + l*5) * (186_000 / Float(count))
        var light = [Float](repeating: 0, count: size*size)
        for i in 0..<count {
            let p = base[i] + sine[i]*s + cosine[i]*c
            let x = cy*p.x + sy*p.z
            let y = -sy*sp*p.x + cp*p.y + cy*sp*p.z
            let z = -sy*cp*p.x - sp*p.y + cy*cp*p.z
            let px = Int(x*scale + diameter/2 + shift), py = Int(y*scale + diameter/2 - shift)
            guard px >= 0, px < size, py >= 0, py < size else { continue }
            let depth = max(0.17, 0.96 + z)
            light[py*size + px] += grain[i] * depth * sqrt(sqrt(depth*depth*depth)) * gain  // степень 1,75 вместо 1,8
        }
        let haze = Self.haze(light, size)
        var pixels = [UInt8](repeating: 255, count: size*size*4)
        for i in 0..<size*size {
            let color = Self.palette[min(255, Int(min(255, light[i]) + haze[i] * 0.36))]
            pixels[i*4] = UInt8(color.x); pixels[i*4+1] = UInt8(color.y); pixels[i*4+2] = UInt8(color.z)
        }
        guard let data = CGDataProvider(data: Data(pixels) as CFData), let space = CGColorSpace(name: CGColorSpace.sRGB)
        else { return nil }
        return CGImage(width: size, height: size, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: size*4, space: space,
                       bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.noneSkipLast.rawValue), provider: data,
                       decode: nil, shouldInterpolate: true, intent: .defaultIntent)
    }

    /// Мягкое свечение: уменьшить вчетверо, размыть, вернуть размер.
    private static func haze(_ light: [Float], _ size: Int) -> [Float] {
        let small = max(1, size/4)
        var cells = [Float](repeating: 0, count: small*small)
        for y in 0..<small*4 where y < size {
            for x in 0..<small*4 where x < size { cells[y/4*small + x/4] += min(255, light[y*size + x]) / 16 }
        }
        for _ in 0..<2 {  // два прохода по трём соседям близки к размытию Гаусса
            for vertical in [false, true] {
                let source = cells
                for y in 0..<small {
                    for x in 0..<small {
                        let i = y*small + x
                        let before = vertical ? (y > 0 ? i - small : i) : (x > 0 ? i - 1 : i)
                        let after = vertical ? (y < small-1 ? i + small : i) : (x < small-1 ? i + 1 : i)
                        cells[i] = (source[before] + source[i] + source[after]) / 3
                    }
                }
            }
        }
        var full = [Float](repeating: 0, count: size*size)
        for y in 0..<size {
            let row = min(small-1, y/4)
            for x in 0..<size { full[y*size + x] = cells[row*small + min(small-1, x/4)] }
        }
        return full
    }
}

public enum SphereMode: Sendable {
    case idle, off, listening, thinking, speaking

    var speed: Double {
        switch self {
        case .idle, .off: 0
        case .listening: 0.68
        case .thinking: 1.15
        case .speaking: 0.56
        }
    }
}

/// Живая сфера. В покое стоит, при разговоре дышит, мышью её можно повернуть.
public struct Sphere: View {
    private static let renderer = SphereRenderer()
    private let mode: SphereMode
    private let level: Double
    private let still: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var yaw = 0.0
    @State private var pitch = 0.0
    @State private var drag = CGSize.zero
    @State private var clock = Clock()

    /// Фаза копится между кадрами, чтобы при смене состояния кольцо не прыгало.
    private final class Clock {
        var phase = 2.4, level = 0.0, last: Date?
        func step(to now: Date, speed: Double, target: Double) {
            let dt = min(0.08, max(0, now.timeIntervalSince(last ?? now)))
            last = now
            phase += dt * speed
            level += (target - level) * (target > level ? 0.5 : 0.22)
        }
    }

    public init(mode: SphereMode, level: Double = 0, still: Bool = false) {
        self.mode = mode; self.level = level; self.still = still
    }

    public var body: some View {
        GeometryReader { area in
            let side = min(area.size.width, area.size.height)
            let paused = still || reduceMotion || mode.speed == 0
            TimelineView(.animation(minimumInterval: 1/30, paused: paused)) { context in
                if let picture = frame(at: context.date, side: side, paused: paused) {
                    Image(decorative: picture, scale: 1).resizable().interpolation(.high)
                        .frame(width: side, height: side)
                        .opacity(mode == .off ? 0.44 : 1)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .contentShape(Rectangle())
        .gesture(DragGesture()
            .onChanged { drag = $0.translation }
            .onEnded { _ in
                yaw += drag.width * 0.008
                pitch += drag.height * 0.008
                drag = .zero
            })
        .onTapGesture(count: 2) { yaw = 0; pitch = 0 }
        .accessibilityHidden(true)
    }

    private func frame(at date: Date, side: CGFloat, paused: Bool) -> CGImage? {
        if !paused { clock.step(to: date, speed: mode.speed, target: level) }
        return Self.renderer.image(size: min(640, Int(side * 1.5)), phase: clock.phase, level: paused ? 0 : clock.level,
                                   yaw: yaw + drag.width*0.008, pitch: pitch + drag.height*0.008)
    }
}
