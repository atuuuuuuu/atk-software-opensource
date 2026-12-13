import ATKCore
import AppKit
import Observation
import UniformTypeIdentifiers

/// App state: one connected mouse (or the demo), its saved settings and the user's draft.
@MainActor @Observable
final class Store {
    enum State: String { case offline, asleep, awake }

    var state = State.offline
    var info: DeviceInfo?
    var battery: Int?
    var saved: Settings?
    var draft: Settings?
    var savedExtras: [String: Int?] = [:]
    var draftExtras: [String: Int?] = [:]
    var message: String?
    var isError = false
    var busy = false
    var demo = false
    var skin = UserDefaults.standard.string(forKey: "skin") ?? "Black" {
        didSet { UserDefaults.standard.set(skin, forKey: "skin") }
    }

    private(set) var mouse: Mouse?
    private var timer: Timer?

    init() {
        timer = Timer.scheduledTimer(withTimeInterval: 4, repeats: true) { [weak self] _ in
            Task { @MainActor in await self?.refresh() }
        }
        if CommandLine.arguments.contains("--demo") { startDemo() } else { Task { await refresh() } }
    }

    var spec: Spec { .shared }
    var sensor: Sensor? { mouse?.sensor }
    var changes: Int {
        guard let s = saved, let d = draft else { return 0 }
        var n = (s.pollingRate != d.pollingRate ? 1 : 0) + (s.activeStage != d.activeStage ? 1 : 0)
        for i in 0..<max(s.stages.count, d.stages.count) {
            let a = s.stages.indices.contains(i) ? s.stages[i] : nil, b = d.stages.indices.contains(i) ? d.stages[i] : nil
            let ca = s.colors.indices.contains(i) ? s.colors[i] : nil, cb = d.colors.indices.contains(i) ? d.colors[i] : nil
            if a != b || ca != cb { n += 1 }
        }
        return n + savedExtras.keys.filter { savedExtras[$0] != draftExtras[$0] }.count
    }

    func notify(_ text: String?, error: Bool = false) {
        message = text
        isError = error
    }

    // MARK: connection

    func startDemo() {
        disconnect()
        demo = true
        mouse = Mouse(transport: FakeDongle())
        notify("Demo mode: a simulated ATK F1 Ultimate. Nothing is sent to real hardware.")
        Task { await refresh() }
    }

    func disconnect() {
        mouse?.close()
        mouse = nil
        demo = false
        info = nil; battery = nil; saved = nil; draft = nil
        savedExtras = [:]; draftExtras = [:]
        state = .offline
    }

    func refresh() async {
        if busy { return }
        if mouse == nil {
            guard let t = try? HIDTransport.find() else { return }
            t.onRemoval = { [weak self] in
                self?.disconnect()
                self?.notify("The dongle was unplugged.")
            }
            mouse = Mouse(transport: t)
            notify(nil)
        }
        guard let mouse else { return }
        busy = true
        defer { busy = false }
        do {
            guard try await mouse.isAwake() else {
                state = .asleep
                notify("The mouse is asleep. Move it to wake it up.")
                return
            }
            if state == .asleep { notify(nil) }
            state = .awake
            info = try await mouse.refreshInfo()
            battery = try await mouse.battery()
            if changes == 0 {
                saved = try await mouse.settings()
                draft = saved
                savedExtras = try await mouse.extras()
                draftExtras = savedExtras
            }
        } catch {
            notify(error.localizedDescription, error: true)
        }
    }

    // MARK: editing

    func setLinkedDPI(_ stage: Int, _ dpi: Int, axis: Int?) {
        guard var d = draft, let sensor, let snapped = try? sensor.snap(dpi) else { return }
        if let axis { d.stages[stage][axis] = snapped } else { d.stages[stage] = [snapped, snapped] }
        draft = d
    }

    func addStage() {
        guard var d = draft, d.stages.count < Wire.maxStages, let sensor, let last = d.stages.last,
              let dpi = try? sensor.snap(last[0] * 2) else { return }
        d.stages.append([dpi, dpi])
        d.colors.append("#ffffff")
        draft = d
    }

    func removeStage(_ i: Int) {
        guard var d = draft, d.stages.count > 1 else { return }
        d.stages.remove(at: i)
        if d.colors.indices.contains(i) { d.colors.remove(at: i) }
        d.activeStage = min(d.activeStage, d.stages.count - 1)
        draft = d
    }

    func revert() {
        draft = saved
        draftExtras = savedExtras
        notify(nil)
    }

    func save() async {
        guard let mouse, let draft else { return }
        busy = true
        defer { busy = false }
        do {
            let extras = draftExtras.compactMapValues { $0 }.filter { savedExtras[$0.key] != $0.value }
            saved = try await mouse.apply(draft, extras: extras)
            self.draft = saved
            savedExtras = try await mouse.extras()
            draftExtras = savedExtras
            if !demo, let b = mouse.backup, let info, let data = try? JSONSerialization.data(withJSONObject: b) {
                UserDefaults.standard.set(data, forKey: "backup-\(info.cid)-\(info.mid)")  // first state before any change
            }
            notify("Saved to the mouse and verified.")
        } catch {
            notify(error.localizedDescription, error: true)
        }
    }

    /// Quick switch from the menu bar: change one thing and save right away.
    func quickApply(_ change: (inout Settings) -> Void) async {
        guard changes == 0, var d = draft else { return notify("Save or revert your changes in the window first.", error: true) }
        change(&d)
        draft = d
        await save()
    }

    // MARK: backup

    func exportBackup() async {
        guard let mouse else { return }
        do {
            let b = try await mouse.makeBackup()
            let panel = NSSavePanel()
            panel.allowedContentTypes = [.json]
            panel.nameFieldStringValue = "atk-backup-\((b["created"] as? String ?? "").replacingOccurrences(of: ":", with: "")).json"
            guard panel.runModal() == .OK, let url = panel.url else { return }
            try JSONSerialization.data(withJSONObject: b, options: [.prettyPrinted, .sortedKeys]).write(to: url)
            notify("Backup saved.")
        } catch { notify(error.localizedDescription, error: true) }
    }

    func importBackup() async {
        guard let mouse else { return }
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.json]
        guard panel.runModal() == .OK, let url = panel.url else { return }
        busy = true
        defer { busy = false }
        do {
            guard let b = try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any] else {
                throw ATKError.invalid("Not a backup file from this app")
            }
            saved = try await mouse.restore(b)
            draft = saved
            savedExtras = try await mouse.extras()
            draftExtras = savedExtras
            notify("Backup restored and verified.")
        } catch { notify(error.localizedDescription, error: true) }
    }
}

extension Array {
    subscript(safe i: Int) -> Element? { indices.contains(i) ? self[i] : nil }
}
