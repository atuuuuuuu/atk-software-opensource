import Foundation

/// A simulated dongle with an ATK F1 Ultimate behind it, built from a real
/// EEPROM dump. Powers demo mode and the tests.
@MainActor
public final class FakeDongle: Transport {
    public var eeprom = [UInt8](repeating: 0, count: 0x200)
    public var cid: UInt8, mid: UInt8, awake: Bool
    public private(set) var sent: [[UInt8]] = []
    private var queue: [[UInt8]] = []

    nonisolated static let dump = "01540451025300550055084d272700074f4f00b76363008f9f9f00173f3f44933f3f44933f3f4493"
        + "3f3f4493ff00005600ff00560000ff56ff00ff57ff00ff57ff00ff57ff00ff57ff00ff57025380d5"
    nonisolated static let dumpA0 = "01ff00ff070946005504510154064f0154015400550055064f00550a4b0055015400"

    public init(cid: UInt8 = 2, mid: UInt8 = 42, awake: Bool = true) {
        self.cid = cid
        self.mid = mid
        self.awake = awake
        let a = Self.bytes(Self.dump), b = Self.bytes(Self.dumpA0)
        eeprom.replaceSubrange(0..<a.count, with: a)
        eeprom.replaceSubrange(0xA0..<0xA0 + b.count, with: b)
    }

    nonisolated static func bytes(_ h: String) -> [UInt8] {
        stride(from: 0, to: h.count, by: 2).map { i in
            UInt8(h[h.index(h.startIndex, offsetBy: i)..<h.index(h.startIndex, offsetBy: i + 2)], radix: 16)!
        }
    }

    public var writes: [[UInt8]] { sent.filter { $0[0] == Wire.Cmd.setEEPROM.rawValue } }

    private func reply(_ cmd: UInt8, _ addr: Int, _ n: Int, _ data: [UInt8]) {
        var r = [UInt8](repeating: 0, count: 16)
        r[0] = cmd; r[2] = UInt8(addr >> 8); r[3] = UInt8(addr & 0xFF); r[4] = UInt8(n)
        r.replaceSubrange(5..<5 + data.count, with: data)
        r[15] = Wire.check(8 + r[0..<15].reduce(0) { $0 + Int($1) })
        queue.append([8] + r)
    }

    public func write(_ p: [UInt8]) throws {
        precondition(p[15] == Wire.check(8 + p[0..<15].reduce(0) { $0 + Int($1) }), "bad checksum")
        sent.append(p)
        let addr = Int(p[2]) << 8 | Int(p[3]), n = Int(p[4])
        switch Wire.Cmd(rawValue: p[0]) {
        case .getStatus: reply(p[0], 0, 1, [awake ? 1 : 0])
        case _ where !awake: break
        case .getEEPROM: reply(p[0], addr, n, Array(eeprom[addr..<addr + n]))
        case .setEEPROM: eeprom.replaceSubrange(addr..<addr + n, with: p[5..<5 + n]); reply(p[0], addr, n, [])
        case .getCidMid: reply(p[0], 0, 3, [cid, mid, Wire.check(Int(cid) + Int(mid))])
        case .getVersion: reply(p[0], 0, 2, [3, 1])
        case .getBattery: reply(p[0], 0, 2, [100, 0])
        default: break
        }
    }

    public func read(timeout: TimeInterval) async -> [UInt8]? { queue.isEmpty ? nil : queue.removeFirst() }
    public func close() {}
}
