import ATKCore
import SwiftUI

// MARK: main window

struct MainView: View {
    @Environment(Store.self) var store

    var body: some View {
        HStack(alignment: .top, spacing: 0) {
            ProductView()
                .frame(minWidth: 360, maxWidth: .infinity, maxHeight: .infinity)
            Divider()
            SettingsView()
                .frame(width: 400)
        }
        .frame(minWidth: 820, minHeight: 620)
        .toolbar {
            ToolbarItem(placement: .navigation) { StatusBadge() }
            ToolbarItemGroup {
                if store.mouse == nil {
                    Button("Try the demo") { store.startDemo() }
                } else if store.demo {
                    Button("Leave demo") { store.disconnect() }
                }
                Menu {
                    Button("Save a backup...") { Task { await store.exportBackup() } }
                    Button("Restore a backup...") { Task { await store.importBackup() } }
                } label: { Label("Backup", systemImage: "externaldrive") }
                    .disabled(store.info?.writable != true)
            }
        }
        .navigationTitle(store.info.map { $0.model + (store.demo ? " (demo)" : "") } ?? "ATK mouse")
        .navigationSubtitle(store.info.map { "\($0.sensorName) sensor, firmware \($0.firmware)" } ?? "")
    }
}

struct StatusBadge: View {
    @Environment(Store.self) var store

    var body: some View {
        HStack(spacing: 8) {
            if let b = store.battery {
                Label("\(b)%", systemImage: b > 60 ? "battery.100" : b > 25 ? "battery.50" : "battery.25")
                    .labelStyle(.titleAndIcon)
                    .monospacedDigit()
            }
            Text(store.state.rawValue)
                .font(.caption.weight(.semibold))
                .padding(.horizontal, 8).padding(.vertical, 3)
                .background(store.state == .awake ? Color.green.opacity(0.25) : Color.secondary.opacity(0.2), in: Capsule())
        }
    }
}

// MARK: product and button viewer

@MainActor @Observable
final class InputMonitor {
    var pressed: Set<Int> = []
    var clicks = 0
    var wheel = 0
    var wheelActive = false
    private var monitor: Any?

    func start() {
        guard monitor == nil else { return }
        let mask: NSEvent.EventTypeMask = [.leftMouseDown, .leftMouseUp, .rightMouseDown, .rightMouseUp, .otherMouseDown, .otherMouseUp, .scrollWheel]
        monitor = NSEvent.addLocalMonitorForEvents(matching: mask) { [weak self] e in
            MainActor.assumeIsolated { self?.handle(e) }
            return e
        }
    }

    private func handle(_ e: NSEvent) {
        switch e.type {
        case .leftMouseDown, .rightMouseDown, .otherMouseDown:
            pressed.insert(e.buttonNumber)
            clicks += 1
        case .leftMouseUp, .rightMouseUp, .otherMouseUp:
            pressed.remove(e.buttonNumber)
        case .scrollWheel where e.scrollingDeltaY != 0 && !e.hasPreciseScrollingDeltas:
            wheel += e.scrollingDeltaY > 0 ? -1 : 1
            wheelActive = true
            Task { try? await Task.sleep(for: .milliseconds(120)); wheelActive = false }
        default: break
        }
    }
}

struct ProductView: View {
    @Environment(Store.self) var store
    @State private var input = InputMonitor()
    @State private var appeared = false

    // Zones as fractions of the 628x1102 product photo: x, y, width, height. Matches the web CSS.
    private let zones: [(Int, CGRect)] = [
        (0, CGRect(x: 0.09, y: 0.015, width: 0.375, height: 0.40)),
        (1, CGRect(x: 0.535, y: 0.015, width: 0.375, height: 0.40)),
        (2, CGRect(x: 0.455, y: 0.11, width: 0.09, height: 0.15)),
        (4, CGRect(x: 0.045, y: 0.30, width: 0.04, height: 0.12)),
        (3, CGRect(x: 0.045, y: 0.43, width: 0.04, height: 0.13)),
    ]

    var body: some View {
        @Bindable var store = store
        VStack(spacing: 16) {
            if let msg = store.message {
                Text(msg)
                    .font(.callout)
                    .foregroundStyle(store.isError ? .red : .primary)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(10)
                    .background(.quaternary.opacity(0.5), in: RoundedRectangle(cornerRadius: 8))
            }
            ZStack(alignment: .topTrailing) {
                GeometryReader { geo in
                    let h = min(geo.size.height, geo.size.width * 1102 / 628)
                    let w = h * 628 / 1102
                    ZStack(alignment: .topLeading) {
                        photo
                        ForEach(zones, id: \.0) { button, r in
                            let on = button == 2 ? (input.pressed.contains(2) || input.wheelActive) : input.pressed.contains(button)
                            RoundedRectangle(cornerRadius: min(r.width * w, r.height * h) / 2.5)
                                .fill(Color.accentColor)
                                .opacity(on ? 0.5 : 0)
                                .frame(width: r.width * w, height: r.height * h)
                                .offset(x: r.minX * w, y: r.minY * h)
                                .animation(.easeOut(duration: 0.09), value: on)
                        }
                        dpiChip.frame(width: w).offset(y: h * 0.55)
                    }
                    .frame(width: w, height: h)
                    .position(x: geo.size.width / 2, y: geo.size.height / 2)
                    .scaleEffect(appeared ? 1 : 0.96)
                    .opacity(appeared ? 1 : 0)
                }
                if let images = store.info?.images, images.count > 1 {
                    Picker("Color", selection: $store.skin) {
                        ForEach(images.keys.sorted(), id: \.self) { Text($0).tag($0) }
                    }
                    .pickerStyle(.segmented)
                    .labelsHidden()
                    .fixedSize()
                }
            }
            HStack(spacing: 24) {
                readout("Clicks", input.clicks)
                readout("Wheel", input.wheel)
                Spacer()
                Text("Click and scroll anywhere in this window to test the buttons.")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
        }
        .padding(20)
        .background(.background.secondary)
        .onAppear {
            input.start()
            withAnimation(.spring(duration: 0.6)) { appeared = true }
        }
    }

    @ViewBuilder private var photo: some View {
        let url = store.info?.images[store.skin] ?? store.info?.images.values.first
        AsyncImage(url: url, transaction: Transaction(animation: .easeOut(duration: 0.3))) { phase in
            if let image = phase.image {
                image.resizable().scaledToFit()
            } else {
                // No photo for this model, or ATK moved the file: a plain outline instead.
                Capsule().strokeBorder(.secondary.opacity(0.4), lineWidth: 2).padding(.horizontal, 12)
            }
        }
    }

    @ViewBuilder private var dpiChip: some View {
        if let d = store.draft, let stage = d.stages[safe: d.activeStage] {
            Text("\(stage[0].formatted()) DPI")
                .font(.headline.monospacedDigit())
                .contentTransition(.numericText())
                .padding(.horizontal, 12).padding(.vertical, 6)
                .background(.black.opacity(0.75), in: Capsule())
                .foregroundStyle(.white)
                .animation(.snappy, value: stage[0])
        }
    }

    private func readout(_ label: String, _ v: Int) -> some View {
        VStack(alignment: .leading) {
            Text(label).font(.caption).foregroundStyle(.secondary)
            Text("\(v)").font(.title3.monospacedDigit().weight(.semibold)).contentTransition(.numericText())
        }
    }
}

// MARK: settings

struct SettingsView: View {
    @Environment(Store.self) var store

    var body: some View {
        VStack(spacing: 0) {
            if let draft = store.draft, let info = store.info {
                Form {
                    Section {
                        ForEach(draft.stages.indices, id: \.self) { i in StageRow(index: i) }
                        Button("Add stage") { store.addStage() }
                            .disabled(draft.stages.count >= Wire.maxStages)
                    } header: {
                        HStack { Text("DPI"); Spacer(); Text("\(info.minDPI.formatted()) to \(info.maxDPI.formatted())").foregroundStyle(.secondary) }
                    }
                    Section("Polling rate") {
                        Picker("Polling rate", selection: Binding(get: { draft.pollingRate }, set: { store.draft?.pollingRate = $0 })) {
                            ForEach(store.spec.pollingRates.keys.sorted(), id: \.self) { hz in
                                Text(hz >= 1000 ? "\(hz / 1000)K" : "\(hz)").tag(hz)
                            }
                        }
                        .pickerStyle(.segmented)
                        .labelsHidden()
                    }
                    Section {
                        ForEach(store.spec.extras) { e in ExtraRow(extra: e) }
                    } header: {
                        HStack { Text("Sensor and buttons"); Spacer(); Text("Not yet tested on hardware").foregroundStyle(.secondary) }
                    }
                }
                .formStyle(.grouped)
                .disabled(!info.writable || store.busy)
                Divider()
                HStack {
                    Text(store.changes == 0 ? "No changes" : "\(store.changes) unsaved change\(store.changes > 1 ? "s" : "")")
                        .foregroundStyle(.secondary)
                    Spacer()
                    Button("Revert") { store.revert() }.disabled(store.changes == 0)
                    Button(store.busy ? "Saving" : "Save to mouse") { Task { await store.save() } }
                        .keyboardShortcut("s")
                        .buttonStyle(.borderedProminent)
                        .disabled(store.changes == 0 || store.busy)
                }
                .padding(12)
            } else {
                ContentUnavailableView {
                    Label(store.state == .asleep ? "The mouse is asleep" : "No mouse connected", systemImage: "computermouse")
                } description: {
                    Text(store.state == .asleep ? "Move it to wake it up." : "Plug in the ATK 8K dongle or the cable.")
                } actions: {
                    if store.mouse == nil { Button("Try the demo") { store.startDemo() } }
                }
            }
        }
    }
}

struct StageRow: View {
    @Environment(Store.self) var store
    let index: Int
    @State private var split = false

    var body: some View {
        if let d = store.draft, let stage = d.stages[safe: index], let info = store.info {
            let isSplit = split || stage[0] != stage[1]
            VStack(alignment: .leading, spacing: 6) {
                HStack {
                    if info.hasDpiLed {
                        ColorPicker("", selection: colorBinding, supportsOpacity: false).labelsHidden().fixedSize()
                    } else {
                        Text("\(index + 1)").font(.callout.monospacedDigit()).foregroundStyle(.secondary).frame(width: 18)
                    }
                    dpiField(stage[0], axis: isSplit ? 0 : nil)
                    if isSplit {
                        Text("Y").foregroundStyle(.secondary)
                        dpiField(stage[1], axis: 1)
                    }
                    Spacer()
                    Button(d.activeStage == index ? "Active" : "Use") { store.draft?.activeStage = index }
                        .buttonStyle(.borderless)
                        .fontWeight(d.activeStage == index ? .semibold : .regular)
                        .disabled(d.activeStage == index)
                    Menu {
                        Toggle("Separate X and Y", isOn: Binding(get: { isSplit }, set: { on in
                            split = on
                            if !on { store.setLinkedDPI(index, stage[0], axis: nil) }
                        }))
                        Button("Remove", role: .destructive) { store.removeStage(index) }.disabled(d.stages.count <= 1)
                    } label: { Image(systemName: "ellipsis") }
                        .menuStyle(.borderlessButton)
                        .menuIndicator(.hidden)
                        .fixedSize()
                }
                Slider(value: Binding(
                    get: { log(Double(stage[0])) },
                    set: { store.setLinkedDPI(index, Int(exp($0)), axis: isSplit ? 0 : nil) }
                ), in: log(Double(max(info.minDPI, 1)))...log(Double(max(info.maxDPI, 2))))
                .labelsHidden()
                .accessibilityLabel("Stage \(index + 1) DPI")
            }
            .padding(.vertical, 2)
        }
    }

    private func dpiField(_ value: Int, axis: Int?) -> some View {
        TextField("DPI", value: Binding(get: { value }, set: { want in
            store.setLinkedDPI(index, want, axis: axis)
            if let snapped = try? store.sensor?.snap(want), snapped != want {
                store.notify("\(want.formatted()) DPI is not storable on this sensor, using \(snapped.formatted()).")
            }
        }), format: .number.grouping(.never))
        .font(.title3.monospacedDigit().weight(.semibold))
        .textFieldStyle(.plain)
        .labelsHidden()
        .frame(width: 70)
    }

    private var colorBinding: Binding<Color> {
        Binding(get: {
            let hex = store.draft?.colors[safe: index] ?? "#ffffff"
            let v = Int(hex.dropFirst(), radix: 16) ?? 0xFFFFFF
            return Color(red: Double(v >> 16 & 0xFF) / 255, green: Double(v >> 8 & 0xFF) / 255, blue: Double(v & 0xFF) / 255)
        }, set: { c in
            guard let rgb = NSColor(c).usingColorSpace(.sRGB) else { return }
            let hex = String(format: "#%02x%02x%02x", Int(rgb.redComponent * 255), Int(rgb.greenComponent * 255), Int(rgb.blueComponent * 255))
            while (store.draft?.colors.count ?? 0) <= index { store.draft?.colors.append("#ffffff") }
            store.draft?.colors[index] = hex
        })
    }
}

struct ExtraRow: View {
    @Environment(Store.self) var store
    let extra: Spec.Extra

    var body: some View {
        if let value = store.draftExtras[extra.key] ?? nil, let info = store.info {
            if extra.isToggle {
                Toggle(extra.label, isOn: Binding(get: { value != 0 }, set: { store.draftExtras[extra.key] = $0 ? 1 : 0 }))
                    .toggleStyle(.switch)
            } else {
                let options = extra.options(for: info.sensorName)
                Picker(selection: Binding(get: { value }, set: { store.draftExtras[extra.key] = $0 })) {
                    if !options.contains(where: { $0.value == value }) {
                        Text("Factory (\(value))").tag(value)  // ATK HUB never offers this value (lift-off 8 on the F1 Ultimate)
                    }
                    ForEach(options, id: \.value) { Text($0.label).tag($0.value) }
                } label: {
                    Text(extra.label)
                    if !options.contains(where: { $0.value == value }) {
                        Text("Factory value; ATK HUB does not say what it means")
                    }
                }
            }
        }
    }
}

// MARK: menu bar

struct MenuBarView: View {
    @Environment(Store.self) var store
    @Environment(\.openWindow) var openWindow

    var body: some View {
        if let info = store.info {
            Text(info.model + (store.demo ? " (demo)" : ""))
            if let b = store.battery { Text("Battery \(b)%") }
        } else {
            Text(store.state == .asleep ? "Mouse asleep" : "No mouse connected")
        }
        Divider()
        if let d = store.saved, store.info?.writable == true {
            Picker("DPI", selection: Binding(get: { d.activeStage }, set: { i in Task { await store.quickApply { $0.activeStage = i } } })) {
                ForEach(d.stages.indices, id: \.self) { i in Text("\(d.stages[i][0].formatted()) DPI").tag(i) }
            }
            Picker("Polling rate", selection: Binding(get: { d.pollingRate }, set: { hz in Task { await store.quickApply { $0.pollingRate = hz } } })) {
                ForEach(store.spec.pollingRates.keys.sorted(), id: \.self) { Text("\($0) Hz").tag($0) }
            }
            Divider()
        }
        Button("Open ATK") {
            openWindow(id: "main")
            NSApp.activate()
        }
        .keyboardShortcut("o")
        Button("Quit") { NSApp.terminate(nil) }.keyboardShortcut("q")
    }
}
