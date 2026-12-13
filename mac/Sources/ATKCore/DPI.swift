import Foundation

/// DPI encoding families, mirrored from atk/dpi.py. A stage is x, y, ex, check;
/// each axis has a 10-bit index (high 2 bits in ex) and 2 flag bits.
struct DPIFamily: Sendable {
    let snap: @Sendable (Int) -> Int
    let encode: @Sendable (Int) -> (index: Int, flags: Int)
    let decode: @Sendable (Int, Int) -> Int?

    static let high = 0b10, double = 0b01

    static func round(_ d: Int, _ step: Int) -> Int { Int((Double(d) / Double(step) + 0.5).rounded(.down)) * step }

    static func all(tableA: [Int], tableB: [Int]) -> [String: DPIFamily] {
        [
            "ultra": DPIFamily(
                snap: { $0 <= 10000 ? round($0, 10) : $0 <= 30000 ? max(10050, round($0, 50)) : round($0, 100) },
                encode: { $0 <= 10000 ? ($0 / 10 - 1, 0) : $0 <= 30000 ? (($0 - 10050) / 50, high) : (($0 / 2 - 10050) / 50, high | double) },
                decode: { i, f in f & high == 0 ? (i + 1) * 10 : (i * 50 + 10050) * (f & double != 0 ? 2 : 1) }),
            "step50": DPIFamily(
                snap: { $0 <= 30000 ? round($0, 50) : round($0, 100) },
                encode: { $0 <= 30000 ? ($0 / 50 - 1, 0) : ($0 / 100 - 1, double) },
                decode: { i, f in (i + 1) * 50 * (f & double != 0 ? 2 : 1) }),
            "core": DPIFamily(
                snap: { round($0, 50) },
                encode: { ($0 / 50 - 1, 0) },
                decode: { i, f in (i + 1) * (f & high != 0 ? 100 : 50) * (f & double != 0 ? 2 : 1) }),
            "table_a": table(tableA),
            "table_b": table(tableB),
        ]
    }

    static func table(_ t: [Int]) -> DPIFamily {
        let reverse = Dictionary(t.enumerated().map { ($1, ($0 + 1) * 50) }, uniquingKeysWith: { a, _ in a })
        return DPIFamily(snap: { round($0, 50) }, encode: { (t[$0 / 50 - 1], 0) },
                         decode: { i, f in reverse[i].map { $0 * (f & high != 0 ? 2 : 1) } })
    }
}

public struct Sensor: Sendable {
    public let name: String
    let family: DPIFamily?
    public let minDPI: Int
    public let maxDPI: Int
    public let tested: Bool

    public var supported: Bool { family != nil }

    /// Nearest DPI this sensor can store, clamped to its range.
    public func snap(_ dpi: Int) throws -> Int {
        guard let family else { throw ATKError.invalid("DPI encoding for \(name) is not supported") }
        return family.snap(min(max(dpi, minDPI), maxDPI))
    }

    public func encode(_ x: Int, _ y: Int? = nil) throws -> [UInt8] {
        guard let family else { throw ATKError.invalid("DPI encoding for \(name) is not supported") }
        let y = y ?? x
        var axes: [(Int, Int)] = []
        for d in [x, y] {
            guard (minDPI...maxDPI).contains(d) else { throw ATKError.invalid("\(d) DPI is outside \(minDPI)-\(maxDPI) for \(name)") }
            guard family.snap(d) == d else { throw ATKError.invalid("\(name) cannot store \(d) DPI; nearest is \(family.snap(d))") }
            axes.append(family.encode(d))
        }
        let (xi, xf) = axes[0], (yi, yf) = axes[1]
        let ex = (yi >> 8 & 3) << 6 | yf << 4 | (xi >> 8 & 3) << 2 | xf
        let stage = [UInt8(xi & 0xFF), UInt8(yi & 0xFF), UInt8(ex)]
        let out = stage + [Wire.check(stage.reduce(0) { $0 + Int($1) })]
        guard try decode(out) == [x, y] else { throw ATKError.invalid("\(name) encoding of \(x)x\(y) does not round-trip") }
        return out
    }

    public func decode(_ s: [UInt8]) throws -> [Int] {
        guard let family else { throw ATKError.invalid("DPI encoding for \(name) is not supported") }
        guard s.count >= 4, s[3] == Wire.check(Int(s[0]) + Int(s[1]) + Int(s[2])) else { throw ATKError.invalid("DPI stage check byte mismatch") }
        let ex = Int(s[2])
        guard let x = family.decode((ex >> 2 & 3) << 8 | Int(s[0]), ex & 3),
              let y = family.decode((ex >> 6 & 3) << 8 | Int(s[1]), ex >> 4 & 3)
        else { throw ATKError.invalid("Unknown DPI register value") }
        return [x, y]
    }
}
