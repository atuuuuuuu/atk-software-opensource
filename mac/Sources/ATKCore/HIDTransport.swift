import Foundation
import IOKit.hid

/// IOKit HID transport for the ATK 8K dongle. Callbacks run on the main run loop.
@MainActor
public final class HIDTransport: Transport {
    private let device: IOHIDDevice
    private var queue: [[UInt8]] = []
    private let buffer = UnsafeMutablePointer<UInt8>.allocate(capacity: 64)
    private var closed = false
    public var onRemoval: (() -> Void)?

    /// Opens the first dongle whose HID collections include the vendor usage page.
    public static func find(spec: Spec = .shared) throws -> HIDTransport {
        let manager = IOHIDManagerCreate(kCFAllocatorDefault, IOOptionBits(kIOHIDOptionsTypeNone))
        let matches = spec.dongles.keys.map { [kIOHIDVendorIDKey: spec.vendorID, kIOHIDProductIDKey: $0] as [String: Any] }
        IOHIDManagerSetDeviceMatchingMultiple(manager, matches as CFArray)
        IOHIDManagerOpen(manager, IOOptionBits(kIOHIDOptionsTypeNone))
        let devices = (IOHIDManagerCopyDevices(manager) as? Set<IOHIDDevice>) ?? []
        guard let device = devices.first(where: { d in
            let pairs = IOHIDDeviceGetProperty(d, kIOHIDDeviceUsagePairsKey as CFString) as? [[String: Int]] ?? []
            return pairs.contains { $0[kIOHIDDeviceUsagePageKey] == spec.usagePage }
        }) else { throw ATKError.notFound }
        guard IOHIDDeviceOpen(device, IOOptionBits(kIOHIDOptionsTypeNone)) == kIOReturnSuccess else { throw ATKError.notFound }
        return HIDTransport(device)
    }

    init(_ device: IOHIDDevice) {
        self.device = device
        let ctx = Unmanaged.passUnretained(self).toOpaque()
        IOHIDDeviceRegisterInputReportCallback(device, buffer, 64, { ctx, _, _, _, reportID, report, length in
            guard let ctx, reportID == 0x08 else { return }
            let me = Unmanaged<HIDTransport>.fromOpaque(ctx).takeUnretainedValue()
            let bytes = Array(UnsafeBufferPointer(start: report, count: length))
            MainActor.assumeIsolated { me.queue.append(bytes) }
        }, ctx)
        IOHIDDeviceRegisterRemovalCallback(device, { ctx, _, _ in
            guard let ctx else { return }
            let me = Unmanaged<HIDTransport>.fromOpaque(ctx).takeUnretainedValue()
            MainActor.assumeIsolated { me.onRemoval?() }
        }, ctx)
        IOHIDDeviceScheduleWithRunLoop(device, CFRunLoopGetMain(), CFRunLoopMode.defaultMode.rawValue)
    }

    public func write(_ packet: [UInt8]) throws {
        let r = packet.withUnsafeBufferPointer {
            IOHIDDeviceSetReport(device, kIOHIDReportTypeOutput, CFIndex(Wire.reportID), $0.baseAddress!, $0.count)
        }
        if r != kIOReturnSuccess { throw ATKError.notFound }
    }

    public func read(timeout: TimeInterval) async -> [UInt8]? {
        let end = Date().addingTimeInterval(timeout)
        while queue.isEmpty, Date() < end { try? await Task.sleep(for: .milliseconds(1)) }
        return queue.isEmpty ? nil : queue.removeFirst()
    }

    public func close() {
        guard !closed else { return }
        closed = true
        IOHIDDeviceUnscheduleFromRunLoop(device, CFRunLoopGetMain(), CFRunLoopMode.defaultMode.rawValue)
        IOHIDDeviceClose(device, IOOptionBits(kIOHIDOptionsTypeNone))
    }
}
