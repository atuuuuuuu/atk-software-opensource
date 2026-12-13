import Foundation

/// The shared spec (atk/web/atk.json): models, DPI tables, extra settings.
/// Resources/atk.json is a copy; a test fails if it drifts from the original.
public struct Spec: Sendable {
    public struct Extra: Sendable, Identifiable {
        public let key: String
        public let addr: Int
        public let label: String
        public let isToggle: Bool
        let options: [(Int, String)]
        let only: [Int: [String]]
        public var id: String { key }

        /// Values allowed on this sensor, with their labels.
        public func options(for sensor: String) -> [(value: Int, label: String)] {
            if isToggle { return [(0, "Off"), (1, "On")] }
            return options.filter { only[$0.0].map { $0.contains(sensor) } ?? true }.map { ($0.0, $0.1) }
        }
    }

    public struct Model: Sendable {
        public let name: String
        public let sensor: Sensor
        public let images: [String: URL]
        public let hasDpiLed: Bool
    }

    public let vendorID: Int
    public let dongles: [Int: String]
    public let usagePage: Int
    public let pollingRates: [Int: UInt8]  // Hz -> stored byte
    public let sensors: [String: Sensor]
    public let extras: [Extra]
    public let dpiVectors: [(sensor: String, dpi: Int, bytes: [UInt8])]
    let models: [[Int]: (name: String, sensor: String, image: String?)]
    let images: [String: [String: URL]]
    let noDpiLed: Set<[Int]>

    public static let shared: Spec = {
        let url = Bundle.module.url(forResource: "atk", withExtension: "json")!
        return try! Spec(data: Data(contentsOf: url))
    }()

    public init(data: Data) throws {
        guard let j = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              let usb = j["usb"] as? [String: Any],
              let tables = j["tables"] as? [String: [Int]],
              let sensors = j["sensors"] as? [String: [String: Any]],
              let rates = j["polling_rates"] as? [String: Int],
              let models = j["models"] as? [[Any]],
              let extras = j["extras"] as? [[String: Any]]
        else { throw ATKError.badSpec }
        vendorID = usb["vendor_id"] as? Int ?? 0
        usagePage = usb["usage_page"] as? Int ?? 0
        dongles = Dictionary(uniqueKeysWithValues: ((usb["dongles"] as? [String: String]) ?? [:]).compactMap { k, v in
            Int(k.dropFirst(2), radix: 16).map { ($0, v) }
        })
        pollingRates = Dictionary(uniqueKeysWithValues: rates.compactMap { k, v in Int(k).map { ($0, UInt8(v)) } })
        let families = DPIFamily.all(tableA: tables["table_a"] ?? [], tableB: tables["table_b"] ?? [])
        self.sensors = Dictionary(uniqueKeysWithValues: sensors.map { name, s in
            (name, Sensor(name: name, family: (s["family"] as? String).flatMap { families[$0] },
                          minDPI: s["min"] as? Int ?? 0, maxDPI: s["max"] as? Int ?? 0, tested: s["tested"] as? Bool ?? false))
        })
        var m: [[Int]: (String, String, String?)] = [:]
        for row in models {
            guard row.count >= 4, let cid = row[0] as? Int, let mid = row[1] as? Int,
                  let sensor = row[2] as? String, let name = row[3] as? String else { continue }
            m[[cid, mid]] = (name, sensor, row.count > 4 ? row[4] as? String : nil)
        }
        self.models = m
        images = ((j["images"] as? [String: [String: String]]) ?? [:]).mapValues { $0.compactMapValues(URL.init(string:)) }
        noDpiLed = Set(((j["features"] as? [String: [String: Bool]]) ?? [:]).compactMap { k, v in
            v["dpi_led"] == false ? k.split(separator: ",").compactMap { Int($0) } : nil
        })
        self.extras = extras.compactMap { e in
            guard let key = e["key"] as? String, let addr = e["addr"] as? Int, let label = e["label"] as? String else { return nil }
            let options = ((e["options"] as? [[Any]]) ?? []).compactMap { o -> (Int, String)? in
                guard o.count == 2, let v = o[0] as? Int, let l = o[1] as? String else { return nil }
                return (v, l)
            }
            let only = Dictionary(uniqueKeysWithValues: ((e["only"] as? [String: [String]]) ?? [:]).compactMap { k, v in Int(k).map { ($0, v) } })
            return Extra(key: key, addr: addr, label: label, isToggle: e["kind"] as? String == "toggle", options: options, only: only)
        }
        dpiVectors = ((j["dpi_vectors"] as? [[Any]]) ?? []).compactMap { v in
            guard v.count == 3, let s = v[0] as? String, let d = v[1] as? Int, let h = v[2] as? String else { return nil }
            return (s, d, stride(from: 0, to: h.count, by: 2).compactMap { i in
                UInt8(h[h.index(h.startIndex, offsetBy: i)..<h.index(h.startIndex, offsetBy: i + 2)], radix: 16)
            })
        }
    }

    public func model(cid: Int, mid: Int) -> Model? {
        guard let m = models[[cid, mid]], let sensor = sensors[m.sensor] else { return nil }
        return Model(name: m.name, sensor: sensor, images: m.image.flatMap { images[$0] } ?? [:],
                     hasDpiLed: !noDpiLed.contains([cid, mid]))
    }
}
