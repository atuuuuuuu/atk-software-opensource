import Foundation
import Testing
@testable import ATKCore

private func hex(_ b: [UInt8]) -> String { b.map { String(format: "%02x", $0) }.joined() }

@Test func bundledSpecMatchesSource() throws {
    // Resources/atk.json must be an exact copy of atk/web/atk.json.
    let source = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        .appendingPathComponent("../../../atk/web/atk.json").standardized
    let copy = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        .appendingPathComponent("../../Sources/ATKCore/Resources/atk.json").standardized
    #expect(try Data(contentsOf: source) == Data(contentsOf: copy), "run mac/sync-spec.sh")
}

@Test func packetMatchesHubCapture() throws {
    let s = Spec.shared
    #expect(hex(try Wire.build(s, .getEEPROM, addr: 0x60, length: 8)) == "080000600800000000000000000000dd")
    #expect(Wire.parse(FakeDongle.bytes("1000000003022a2900000000000000e5"))?.data[1] == 42)
    #expect(Wire.parse(FakeDongle.bytes("1000000003022a290000000000000000")) == nil)
    #expect(throws: ATKError.self) { try Wire.build(s, .setEEPROM, addr: 0x60, data: [1, 0x54]) }
}

@Test func dpiVectorsSharedWithPythonAndWeb() throws {
    let s = Spec.shared
    #expect(s.dpiVectors.count > 50)
    for v in s.dpiVectors {
        let sensor = try #require(s.sensors[v.sensor])
        #expect(try sensor.encode(v.dpi) == v.bytes, "\(v.sensor) \(v.dpi)")
        #expect(try sensor.decode(v.bytes) == [v.dpi, v.dpi])
    }
    let ultra = try #require(s.sensors["PAW3950Ultra"])
    #expect(try ultra.snap(10020) == 10050)
    #expect(throws: ATKError.self) { try ultra.encode(1234) }
    #expect(throws: ATKError.self) { try s.sensors["PAW3955MASTER"]!.encode(800) }
}

@Test func modelLookup() throws {
    let m = try #require(Spec.shared.model(cid: 2, mid: 42))
    #expect(m.name == "ATK F1 Ultimate")
    #expect(m.hasDpiLed == false)
    #expect(m.images["Black"]?.host == "bpcdn.atkgear.com")
    let lod = try #require(Spec.shared.extras.first { $0.key == "lift_off" })
    #expect(lod.options(for: "PAW3950Ultra").map(\.value) == [1, 2])
    #expect(lod.options(for: "PAW3950").map(\.value) == [1, 2, 3])
}

@MainActor @Test func readsRealSettings() async throws {
    let m = Mouse(transport: FakeDongle())
    let s = try await m.settings()
    #expect(s == Settings(pollingRate: 1000, stages: [[400, 400], [800, 800], [1000, 1000], [1600, 1600]],
                          activeStage: 2, colors: ["#ff0000", "#00ff00", "#0000ff", "#ff00ff"]))
    let e = try await m.extras()
    #expect(e["lift_off"] == 8 && e["debounce"] == 4 && e["motion_sync"] == 1 && e["corded_mode"] == 0)
    #expect(try await m.battery() == 100)
    #expect(m.info?.model == "ATK F1 Ultimate")
}

@MainActor @Test func applyWritesVerifiesAndBacksUp() async throws {
    let d = FakeDongle()
    let m = Mouse(transport: d)
    var s = try await m.settings()
    s.pollingRate = 8000
    s.stages = [[400, 400], [1600, 800]]
    s.activeStage = 1
    let out = try await m.apply(s, extras: ["motion_sync": 0, "debounce": 8])
    #expect(out.pollingRate == 8000 && out.stages == [[400, 400], [1600, 800]] && out.activeStage == 1)
    #expect(try await m.extras()["debounce"] == 8)
    let backup = try #require(m.backup)
    #expect((backup["eeprom"] as? [String: String])?["0x0000"] == "015404510253")
    try await m.restore(backup)
    #expect(try await m.settings().stages.count == 4)
}

@MainActor @Test func badInputWritesNothing() async throws {
    let base = Settings(pollingRate: 1000, stages: [[400, 400]], activeStage: 0, colors: [])
    var cases: [(Settings?, [String: Int])] = []
    var s = base; s.pollingRate = 3000; cases.append((s, [:]))
    s = base; s.stages = []; cases.append((s, [:]))
    s = base; s.stages = [[1234, 1234]]; cases.append((s, [:]))
    s = base; s.activeStage = 5; cases.append((s, [:]))
    s = base; s.colors = ["red"]; cases.append((s, [:]))
    cases += [(nil, ["debounce": 3]), (nil, ["lift_off": 3]), (nil, ["nope": 1])]
    for (settings, extras) in cases {
        let d = FakeDongle()
        await #expect(throws: ATKError.self) { try await Mouse(transport: d).apply(settings, extras: extras) }
        #expect(d.writes.isEmpty)
    }
}

@MainActor @Test func untestedModelReadOnlyAndAsleep() async throws {
    let d = FakeDongle(mid: 36)
    await #expect(throws: ATKError.self) { try await Mouse(transport: d).apply(nil, extras: ["motion_sync": 0]) }
    #expect(d.writes.isEmpty)
    await #expect(throws: ATKError.asleep) { try await Mouse(transport: FakeDongle(awake: false)).settings() }
}
