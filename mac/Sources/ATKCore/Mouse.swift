import Foundation

@MainActor
public protocol Transport: AnyObject {
    func write(_ packet: [UInt8]) throws
    /// Next queued input report, waiting up to `timeout` seconds.
    func read(timeout: TimeInterval) async -> [UInt8]?
    func close()
}

public struct DeviceInfo: Sendable, Equatable {
    public let cid: Int, mid: Int
    public let model: String
    public let sensorName: String
    public let firmware: String
    public let minDPI: Int, maxDPI: Int
    public let tested: Bool
    public let writable: Bool
    public let hasDpiLed: Bool
    public let images: [String: URL]
}

public struct Settings: Sendable, Equatable {
    public var pollingRate: Int
    public var stages: [[Int]]  // [x, y] per stage
    public var activeStage: Int
    public var colors: [String]  // "#rrggbb"

    public init(pollingRate: Int, stages: [[Int]], activeStage: Int, colors: [String]) {
        self.pollingRate = pollingRate
        self.stages = stages
        self.activeStage = activeStage
        self.colors = colors
    }
}

/// Mouse driver. Same rules as atk/mouse.py: allowed commands only, whitelisted
/// EEPROM only, validate before writing, verify every write, back up first.
@MainActor
public final class Mouse {
    public let spec: Spec
    let transport: Transport
    let allowUntested: Bool
    public private(set) var info: DeviceInfo?
    public private(set) var sensor: Sensor?
    public private(set) var backup: [String: Any]?
    public private(set) var log: [(date: Date, out: Bool, hex: String)] = []
    private var busy = false

    public init(spec: Spec = .shared, transport: Transport, allowUntested: Bool = false) {
        self.spec = spec
        self.transport = transport
        self.allowUntested = allowUntested
    }

    public func close() { transport.close() }

    // MARK: transport

    func xfer(_ packet: [UInt8], timeout: TimeInterval = 0.5) async throws -> Wire.Reply {
        while busy { try await Task.sleep(for: .milliseconds(2)) }  // one packet in flight
        busy = true
        defer { busy = false }
        while await transport.read(timeout: 0) != nil {}  // drop stale replies
        try transport.write(packet)
        record(true, packet)
        let end = Date().addingTimeInterval(timeout)
        while Date() < end {
            guard let raw = await transport.read(timeout: end.timeIntervalSinceNow) else { continue }
            record(false, raw)
            if let r = Wire.parse(raw), r.cmd == packet[0], r.addr == Int(packet[2]) << 8 | Int(packet[3]) { return r }
        }
        busy = false
        if packet[0] != Wire.Cmd.getStatus.rawValue, !(try await isAwake()) { throw ATKError.asleep }
        throw ATKError.noReply(packet[0])
    }

    private func record(_ out: Bool, _ bytes: [UInt8]) {
        log.append((Date(), out, bytes.suffix(16).map { String(format: "%02x", $0) }.joined(separator: " ")))
        if log.count > 400 { log.removeFirst() }
    }

    // MARK: reads

    public func isAwake() async throws -> Bool { try await xfer(Wire.build(spec, .getStatus)).data[0] != 0 }

    public func battery() async throws -> Int { Int(try await xfer(Wire.build(spec, .getBattery)).data[0]) }

    public func read(_ addr: Int, _ length: Int) async throws -> [UInt8] {
        var out: [UInt8] = []
        for i in stride(from: 0, to: length, by: Wire.maxData) {
            let n = min(Wire.maxData, length - i)
            out += try await xfer(Wire.build(spec, .getEEPROM, addr: addr + i, length: n)).data.prefix(n)
        }
        return out
    }

    /// Model info. Re-reads CID/MID every call so a newly paired mouse is never written with another model's encoding.
    @discardableResult
    public func refreshInfo() async throws -> DeviceInfo {
        let d = try await xfer(Wire.build(spec, .getCidMid)).data
        let cid = Int(d[0]), mid = Int(d[1])
        if let info, info.cid == cid, info.mid == mid { return info }
        let v = try await xfer(Wire.build(spec, .getVersion)).data
        let model = spec.model(cid: cid, mid: mid)
        sensor = model?.sensor
        let tested = model?.sensor.tested ?? false
        let info = DeviceInfo(
            cid: cid, mid: mid, model: model?.name ?? "Unknown mouse (CID \(cid), MID \(mid))",
            sensorName: model?.sensor.name ?? "unknown", firmware: "\(v[0]).\(v[1])",
            minDPI: model?.sensor.minDPI ?? 0, maxDPI: model?.sensor.maxDPI ?? 0, tested: tested,
            writable: (model?.sensor.supported ?? false) && (tested || allowUntested),
            hasDpiLed: model?.hasDpiLed ?? true, images: model?.images ?? [:])
        self.info = info
        return info
    }

    public func settings() async throws -> Settings {
        let p = try checked(try await read(Wire.Addr.reportRate, 6))
        let rates = Dictionary(uniqueKeysWithValues: spec.pollingRates.map { (Int($1), $0) })
        guard let rate = rates[p[0]], (1...Wire.maxStages).contains(p[1]), p[2] < p[1] else {
            throw ATKError.invalid("Unexpected values in EEPROM: rate \(p[0]), stages \(p[1]), active \(p[2])")
        }
        if info == nil { try await refreshInfo() }
        let raw = try await read(Wire.Addr.dpiStages, p[1] * 4)
        let stages = try sensor?.supported == true
            ? stride(from: 0, to: raw.count, by: 4).map { try sensor!.decode(Array(raw[$0..<$0 + 4])) } : []
        let c = try await read(Wire.Addr.dpiColors, p[1] * 4)
        let colors = stride(from: 0, to: c.count, by: 4).map { String(format: "#%02x%02x%02x", c[$0], c[$0 + 1], c[$0 + 2]) }
        return Settings(pollingRate: rate, stages: stages, activeStage: p[2], colors: colors)
    }

    /// Extra settings by key; nil where the stored value fails its check byte.
    public func extras() async throws -> [String: Int?] {
        var out: [String: Int?] = [:]
        for e in spec.extras { out[e.key] = Wire.pairs(try await read(e.addr, 2)).first ?? nil }
        return out
    }

    private func checked(_ bytes: [UInt8]) throws -> [Int] {
        let v = Wire.pairs(bytes)
        guard !v.contains(where: { $0 == nil }) else { throw ATKError.invalid("EEPROM check byte mismatch; refusing to continue") }
        return v.map { $0! }
    }

    // MARK: writes

    /// Change any subset of settings. Validates everything first, then writes only changed bytes.
    @discardableResult
    public func apply(_ new: Settings? = nil, extras: [String: Int] = [:]) async throws -> Settings {
        let info = try await refreshInfo()
        guard info.writable, let sensor else { throw ATKError.readOnly("\(info.model) (\(info.sensorName))") }
        let cur = try await settings()
        let s = new ?? cur
        guard let rateByte = spec.pollingRates[s.pollingRate] else { throw ATKError.invalid("Unsupported polling rate") }
        guard (1...Wire.maxStages).contains(s.stages.count) else { throw ATKError.invalid("Give 1 to \(Wire.maxStages) DPI stages") }
        let stageBytes = try s.stages.flatMap { st -> [UInt8] in
            guard st.count == 2 else { throw ATKError.invalid("A stage needs x and y") }
            return try sensor.encode(st[0], st[1])
        }
        guard (0..<s.stages.count).contains(s.activeStage) else { throw ATKError.invalid("Active stage out of range") }
        var colors = s.colors
        while colors.count < s.stages.count { colors.append("#ffffff") }
        let colorBytes = try colors.prefix(s.stages.count).flatMap(Self.colorBytes)
        let extraWrites = try extras.map { key, value -> (Int, [UInt8]) in
            guard let e = spec.extras.first(where: { $0.key == key }) else { throw ATKError.invalid("Unknown setting \(key)") }
            guard e.options(for: info.sensorName).contains(where: { $0.value == value }) else { throw ATKError.invalid("\(e.label) cannot be \(value)") }
            return (e.addr, [UInt8(value), Wire.check(value)])
        }
        let rateBlock = [Int(rateByte), s.stages.count, s.activeStage].flatMap { [UInt8($0), Wire.check($0)] }

        if backup == nil { backup = try await makeBackup() }
        try await write(Wire.Addr.dpiStages, stageBytes)  // stage data before the stage count
        try await write(Wire.Addr.dpiColors, colorBytes)
        try await write(Wire.Addr.reportRate, rateBlock)
        for (addr, data) in extraWrites { try await write(addr, data) }
        return try await settings()
    }

    private func write(_ addr: Int, _ data: [UInt8]) async throws {
        let current = try await read(addr, data.count)
        for i in stride(from: 0, to: data.count, by: Wire.maxData) {
            let chunk = Array(data[i..<min(i + Wire.maxData, data.count)])
            if Array(current[i..<i + chunk.count]) == chunk { continue }  // unchanged: save EEPROM wear
            _ = try await xfer(Wire.build(spec, .setEEPROM, addr: addr + i, data: chunk))
            guard try await read(addr + i, chunk.count) == chunk else { throw ATKError.verifyFailed(addr + i) }
        }
    }

    static func colorBytes(_ hex: String) throws -> [UInt8] {
        let h = hex.hasPrefix("#") ? String(hex.dropFirst()) : hex
        guard h.count == 6, let v = Int(h, radix: 16) else { throw ATKError.invalid("Color \(hex) must look like #rrggbb") }
        let rgb = [UInt8(v >> 16 & 0xFF), UInt8(v >> 8 & 0xFF), UInt8(v & 0xFF)]
        return rgb + [Wire.check(rgb.reduce(0) { $0 + Int($1) })]
    }

    // MARK: backup

    var backupRanges: [Range<Int>] { Wire.writable(spec) }

    public func makeBackup() async throws -> [String: Any] {
        let info = try await refreshInfo()
        var eeprom: [String: String] = [:]
        for r in backupRanges {
            eeprom[String(format: "0x%04x", r.lowerBound)] = try await read(r.lowerBound, r.count).map { String(format: "%02x", $0) }.joined()
        }
        return ["format": 1, "model": info.model, "cid": info.cid, "mid": info.mid,
                "created": ISO8601DateFormatter().string(from: Date()), "eeprom": eeprom]
    }

    @discardableResult
    public func restore(_ b: [String: Any]) async throws -> Settings {
        let info = try await refreshInfo()
        guard info.writable, let sensor else { throw ATKError.readOnly(info.model) }
        guard b["format"] as? Int == 1 else { throw ATKError.invalid("Not a backup file from this app") }
        guard b["cid"] as? Int == info.cid, b["mid"] as? Int == info.mid else {
            throw ATKError.invalid("Backup is for \(b["model"] as? String ?? "another mouse"), not \(info.model)")
        }
        guard let eeprom = b["eeprom"] as? [String: String] else { throw ATKError.invalid("Backup file is damaged") }
        var blocks: [(Int, [UInt8])] = []
        for r in backupRanges {
            guard let h = eeprom[String(format: "0x%04x", r.lowerBound)], h.count == r.count * 2,
                  let bytes = Optional(stride(from: 0, to: h.count, by: 2).compactMap({ i in
                      UInt8(h[h.index(h.startIndex, offsetBy: i)..<h.index(h.startIndex, offsetBy: i + 2)], radix: 16)
                  })), bytes.count == r.count
            else { throw ATKError.invalid("Backup file is damaged") }
            blocks.append((r.lowerBound, bytes))
        }
        let p = try checked(blocks[0].1)
        guard spec.pollingRates.values.contains(UInt8(p[0])), (1...Wire.maxStages).contains(p[1]), p[2] < p[1] else {
            throw ATKError.invalid("Backup holds invalid settings")
        }
        for i in stride(from: 0, to: p[1] * 4, by: 4) { _ = try sensor.decode(Array(blocks[1].1[i..<i + 4])) }
        if backup == nil { backup = try await makeBackup() }
        for (a, data) in [blocks[1], blocks[2], blocks[0]] + blocks.dropFirst(3) { try await write(a, data) }
        return try await settings()
    }
}
