import Foundation

/// Wire format, mirrored from atk/protocol.py. HID report 0x08, 16 bytes:
/// cmd, 0, addr_hi, addr_lo, length, data[10], checksum.
public enum Wire {
    public static let reportID: UInt8 = 0x08
    public static let maxData = 10
    public static let maxStages = 8

    public enum Cmd: UInt8, CaseIterable, Sendable {
        case getStatus = 0x03, getBattery = 0x04, setEEPROM = 0x07, getEEPROM = 0x08
        case getCidMid = 0x10, getVersion = 0x12
    }

    public enum Addr {
        public static let reportRate = 0x00
        public static let dpiStages = 0x0C
        public static let dpiColors = 0x2C
    }

    public static func check(_ v: Int) -> UInt8 { UInt8(truncatingIfNeeded: 0x55 - v) }

    public static func writable(_ spec: Spec) -> [Range<Int>] {
        let fixed: [Range<Int>] = [
            Addr.reportRate..<(Addr.reportRate + 6),
            Addr.dpiStages..<(Addr.dpiStages + maxStages * 4),
            Addr.dpiColors..<(Addr.dpiColors + maxStages * 4),
        ]
        let extras: [Range<Int>] = spec.extras.map { e in e.addr..<(e.addr + 2) }
        return fixed + extras
    }

    /// 16-byte packet without the report ID. Only allowed commands, only whitelisted writes.
    public static func build(_ spec: Spec, _ cmd: Cmd, addr: Int = 0, data: [UInt8] = [], length: Int? = nil) throws -> [UInt8] {
        guard data.count <= maxData, (0...0xFFFF).contains(addr) else { throw ATKError.invalid("bad packet") }
        if cmd == .setEEPROM, !writable(spec).contains(where: { $0.lowerBound <= addr && addr + data.count <= $0.upperBound }) {
            throw ATKError.invalid(String(format: "EEPROM 0x%04x is not writable", addr))
        }
        var p = [UInt8](repeating: 0, count: 16)
        p[0] = cmd.rawValue
        p[2] = UInt8(addr >> 8)
        p[3] = UInt8(addr & 0xFF)
        p[4] = UInt8(length ?? data.count)
        p.replaceSubrange(5..<5 + data.count, with: data)
        p[15] = check(Int(reportID) + p[0..<15].reduce(0) { $0 + Int($1) })
        return p
    }

    public struct Reply: Sendable {
        public let cmd: UInt8
        public let addr: Int
        public let length: Int
        public let data: [UInt8]
    }

    public static func parse(_ raw: [UInt8]) -> Reply? {
        let b = raw.count == 17 && raw[0] == reportID ? Array(raw.dropFirst()) : raw
        guard b.count == 16, b[15] == check(Int(reportID) + b[0..<15].reduce(0) { $0 + Int($1) }) else { return nil }
        return Reply(cmd: b[0], addr: Int(b[2]) << 8 | Int(b[3]), length: Int(b[4]), data: Array(b[5..<15]))
    }

    /// Value/check byte pairs; nil where the check byte is wrong.
    public static func pairs(_ bytes: [UInt8]) -> [Int?] {
        stride(from: 0, to: bytes.count - 1, by: 2).map { i in bytes[i + 1] == check(Int(bytes[i])) ? Int(bytes[i]) : nil }
    }
}

public enum ATKError: LocalizedError, Equatable {
    case badSpec, notFound, asleep, noReply(UInt8), invalid(String), readOnly(String), verifyFailed(Int)

    public var errorDescription: String? {
        switch self {
        case .badSpec: "The device table is damaged."
        case .notFound: "No ATK 8K dongle found. Plug in the dongle or the cable."
        case .asleep: "The mouse is asleep. Move it to wake it up."
        case .noReply(let c): String(format: "No reply to command 0x%02x.", c)
        case .invalid(let m): m
        case .readOnly(let m): "\(m) is read-only: its DPI encoding is untested."
        case .verifyFailed(let a): String(format: "Write to EEPROM 0x%04x did not verify.", a)
        }
    }
}
