import SwiftUI

enum SettingsPage: String, CaseIterable {
    case screen, graphics, metal, audio, hud, controls, metrics

    var title: String {
        switch self {
        case .screen: return L10n.display
        case .graphics: return L10n.graphics
        case .metal: return "MetalFX"
        case .audio: return L10n.soundLanguages
        case .hud: return L10n.hud
        case .controls: return L10n.controls
        case .metrics: return L10n.metrics
        }
    }

    var symbol: String {
        switch self {
        case .screen: return "display"
        case .graphics: return "mountain.2"
        case .metal: return "square.2.layers.3d"
        case .audio: return "waveform"
        case .hud: return "rectangle.inset.filled"
        case .controls: return "gamecontroller"
        case .metrics: return "chart.xyaxis.line"
        }
    }
}

final class EngineEdit: ObservableObject, Identifiable {
    @Published var preferences: EngineSettings
    @Published var page: SettingsPage
    @Published var error: String?
    @Published var text: String
    @Published var voice: String
    @Published var player: GameProfile?
    @Published var profileWarning: String?
    @Published var confirmingReset = false
    @Published var contextStatus = GameFunctionKeys.Status.needsAccess
    func refreshAccess() {
        #if !LAUNCHER_UI_TEST
        contextStatus = GameFunctionKeys.status
        #endif
    }
    let root: URL
    private(set) var choices = [URL]()

    init(_ preferences: EngineSettings, root: URL, player: String, text: String, voice: String, page: SettingsPage) {
        self.preferences = preferences
        self.root = root
        self.text = text
        self.voice = voice
        self.page = page
        do {
            choices = try GameProfile.files(in: root)
            if let file = choices.first(where: { $0.deletingLastPathComponent().lastPathComponent == player }) {
                choose(file)
            } else if choices.count == 1, let file = choices.first { choose(file) }
        } catch { profileWarning = L10n.checkProfile }
    }

    func choose(_ file: URL) {
        guard choices.contains(file), player?.changed != true else { return }
        player = nil
        profileWarning = nil
        do { player = try GameProfile(root: root, file: file) }
        catch { profileWarning = L10n.checkProfile }
    }
}

struct EnginePanel: View {
    @ObservedObject var model: Launcher
    @ObservedObject var editor: EngineEdit
    @Environment(\.dismiss) private var dismiss

    private var fx: FXSupport { editor.preferences.support }

    private func selection(_ key: GameOption) -> Binding<Int> {
        Binding(get: { editor.preferences[key] }, set: { editor.preferences[key] = $0 })
    }

    private func player(_ key: PlayerKey) -> Binding<Int> {
        Binding(get: { editor.player?[key] ?? 0 }, set: { editor.player?[key] = $0 })
    }

    private func enabled(_ value: Binding<Int>) -> Binding<Bool> {
        Binding(get: { value.wrappedValue == 1 }, set: { value.wrappedValue = $0 ? 1 : 0 })
    }

    private func row<V: View>(_ label: String, @ViewBuilder _ control: () -> V) -> some View {
        HStack(spacing: 18) {
            Text(label).fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 4)
            control().accessibilityLabel(label)
        }.frame(minHeight: 26)
    }

    private func picker(_ label: String, _ value: Binding<Int>, _ choices: [String]) -> some View {
        row(label) {
            Picker(label, selection: value) {
                ForEach(choices.indices, id: \.self) { i in Text(choices[i]).tag(i) }
            }.labelsHidden().frame(width: 213, alignment: .trailing)
        }
    }

    private func toggle(_ label: String, _ value: Binding<Int>) -> some View {
        row(label) {
            Toggle(label, isOn: enabled(value)).labelsHidden().toggleStyle(.switch).controlSize(.small)
        }
    }

    @ViewBuilder private func flag(_ label: String, _ key: PlayerKey) -> some View {
        if editor.player?.has(key) == true { toggle(label, player(key)) }
    }

    private func percent(_ label: String, _ value: Binding<Int>, range: ClosedRange<Int> = 0...100,
                         step: Double = 1) -> some View {
        HStack(spacing: 12) {
            Text(label).frame(width: 184, alignment: .leading).fixedSize(horizontal: false, vertical: true)
            Slider(value: Binding(get: { Double(value.wrappedValue) }, set: {
                value.wrappedValue = Int(($0 / step).rounded() * step)
            }), in: Double(range.lowerBound)...Double(range.upperBound))
                .accessibilityLabel(label).tint(gold)
                .accessibilityValue("\(value.wrappedValue)%")
                .accessibilityAdjustableAction { direction in
                    let delta = direction == .increment ? Int(step) : -Int(step)
                    value.wrappedValue = min(range.upperBound, max(range.lowerBound, value.wrappedValue + delta))
                }
            Text("\(value.wrappedValue)%").monospacedDigit().foregroundStyle(gold)
                .frame(width: 48, alignment: .trailing)
        }.frame(minHeight: 25)
    }

    private func note(_ text: String) -> some View {
        Text(text).font(.system(size: 12.5)).foregroundStyle(muted)
            .fixedSize(horizontal: false, vertical: true).lineSpacing(2)
            .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var playerHint: some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: "person.crop.circle").foregroundStyle(gold)
            note(editor.profileWarning ?? (editor.choices.isEmpty ? L10n.createFirst : L10n.needsPlayer))
        }
        .padding(14).background(gold.opacity(0.06), in: RoundedRectangle(cornerRadius: 9))
    }

    @ViewBuilder private var playerPicker: some View {
        if editor.choices.count > 1 {
            Picker(L10n.player, selection: Binding<URL?>(
                get: { editor.player?.file }, set: { if let url = $0 { editor.choose(url) } })) {
                    Text(L10n.player).tag(URL?.none)
                    ForEach(editor.choices, id: \.self) { file in
                        Text(file.deletingLastPathComponent().lastPathComponent).tag(Optional(file))
                    }
                }
                .labelsHidden().frame(width: 168)
                .disabled(editor.player?.changed == true)
                .help(editor.player?.changed == true ? L10n.switchHelp : L10n.playerHelp)
        } else if let player = editor.player {
            Label(player.name, systemImage: "person.crop.circle").font(.callout).foregroundStyle(muted)
                .lineLimit(1).truncationMode(.middle).frame(maxWidth: 180, alignment: .trailing)
        }
    }

    private var scale: some View {
        let mode = editor.player?.mode
        let maxScale = mode?.maxScale ?? 300
        let request = editor.preferences[.uiScale]
        let actual = min(maxScale, request)
        let value = Binding<Int>(get: { min(maxScale, editor.preferences[.uiScale]) },
                                 set: { editor.preferences[.uiScale] = min(maxScale, $0) })
        return VStack(alignment: .leading, spacing: 7) {
            percent(L10n.scaleUI, value, range: 100...max(101, maxScale))
                .disabled(maxScale == 100)
            HStack(spacing: 16) {
                if let mode, mode.fullHDScale > 100 {
                    Button(L10n.likeFullHD(mode.fullHDScale)) { value.wrappedValue = mode.fullHDScale }
                        .disabled(actual == mode.fullHDScale && request == actual)
                }
                Spacer()
                Button(L10n.nativeUI) { value.wrappedValue = 100 }.disabled(request == 100)
            }.buttonStyle(.plain).foregroundStyle(gold).font(.callout)
            if maxScale == 100 { note(L10n.smallMode) }
            else if request > actual { note(L10n.fits(request, actual)) }
        }.help(L10n.hudHelp)
    }

    @ViewBuilder private var display: some View {
        picker(L10n.windowMode, selection(.mode), [L10n.windowed, L10n.borderless, L10n.fullscreen])
        if let game = editor.player {
            if game.has(.resolution) {
                picker(L10n.resolution, player(.resolution), DisplayMode.fixed.map(\.title))
            } else { row(L10n.resolution) { Text(L10n.otherMode).foregroundStyle(muted) } }
            if fx.interfaceSizing { scale; note(L10n.hudHelp) }
            Divider()
            if game.has(.refresh) {
                picker(L10n.refresh, player(.refresh), DisplayMode.rates.map { "\($0) " + L10n.hz })
            }
            flag(L10n.vsync, .sync)
            note(L10n.rateNote)
        } else {
            if fx.interfaceSizing { scale }
            playerHint
        }
        Divider()
        picker(L10n.imageFilter, selection(.filter), [L10n.nearest, L10n.bilinear])
            .disabled(editor.preferences.activeScaler != 0)
        if editor.preferences.activeScaler != 0 { note(L10n.filterHelp) }
    }

    @ViewBuilder private var graphics: some View {
        if let game = editor.player {
            let keys: [PlayerKey] = [.textures, .meshes, .effects, .shadows]
            let labels = [L10n.textures, L10n.meshes, L10n.effects, L10n.shadowQuality]
            HStack {
                Text(L10n.quality).foregroundStyle(muted)
                Spacer()
                Button(L10n.maxDetail) {
                    for key in keys { editor.player?[key] = 3 }
                }.buttonStyle(.plain).foregroundStyle(gold)
                    .disabled(keys.allSatisfy { !game.has($0) || game[$0] == 3 })
            }
            ForEach(keys.indices, id: \.self) { i in
                if game.has(keys[i]) { picker(labels[i], player(keys[i]), L10n.levels) }
            }
        } else { playerHint }
        Divider()
        toggle(L10n.filterShadows, selection(.softShadows)).help(L10n.shadowHelp)
        if fx.highResolutionShadows {
            picker(L10n.shadowMap, selection(.shadowMap), [L10n.shadowDefault, L10n.shadowMore])
            note(L10n.shadowMapHelp)
        }
        DisclosureGroup(L10n.more) {
            picker(L10n.adapter, selection(.adapter), [L10n.automatic, "Radeon 9800 Pro", "GeForce 6800 GT",
                           "Intel GMA 950", "Radeon X1900 XT", "GeForce 8800 GTX", "GeForce GTX 480"])
                .padding(.top, 8)
            note(L10n.adapterHelp)
        }
    }

    @ViewBuilder private var metal: some View {
        Label(fx.device, systemImage: "cpu").foregroundStyle(gold)
        if fx.version == 0 { note(L10n.updateForFX) }
        row(L10n.scaler) {
            Picker(L10n.scaler, selection: Binding(get: { editor.preferences.activeScaler },
                                                 set: { editor.preferences[.scaler] = $0 })) {
                Text(L10n.off).tag(0)
                Text("Spatial").tag(1).disabled(!fx.spatial)
                Text("Temporal").tag(2).disabled(!fx.temporal)
            }.labelsHidden().frame(width: 213, alignment: .trailing).disabled(!fx.spatial && !fx.temporal)
        }
        picker(L10n.scaleLimit, selection(.factor), [L10n.auto, L10n.scale133, L10n.scale150, "2×"])
            .disabled(editor.preferences.activeScaler == 0)
        if fx.spatial || fx.temporal {
            note(editor.preferences.activeScaler == 2 ? L10n.temporalHelp : L10n.spatialHelp)
        }
        Divider()
        toggle(L10n.frameGeneration, Binding(get: { editor.preferences.generatesFrames ? 1 : 0 },
                                             set: { editor.preferences[.interpolate] = $0 }))
            .disabled(!fx.interpolation)
        note(fx.interpolation ? L10n.frameHelp : L10n.noFrames)
    }

    private func packPicker(_ name: String, _ options: [LanguagePack], _ value: Binding<String>) -> some View {
        row(name) {
            Picker(name, selection: value) {
                ForEach(options) { pack in Text(pack.label).tag(pack.id) }
            }.labelsHidden().frame(width: 213, alignment: .trailing)
        }
    }

    @ViewBuilder private var sound: some View {
        packPicker(L10n.textLabel, model.catalog.filter { !$0.text.isEmpty }, $editor.text)
        packPicker(L10n.voiceLabel, model.catalog.filter { !$0.audio.isEmpty }, $editor.voice)
        HStack {
            Button { model.addPack(to: editor) } label: {
                Label(L10n.importLanguage, systemImage: "plus.circle").foregroundStyle(gold)
            }.buttonStyle(.plain)
            Spacer()
            if editor.player?.has(.subtitles) == true {
                Toggle(L10n.subtitles, isOn: enabled(player(.subtitles))).toggleStyle(.checkbox)
            }
        }
        Divider()
        if let game = editor.player {
            if game.has(.sound) { percent(L10n.volume, player(.sound)) }
            if game.has(.music) { percent(L10n.music, player(.music)) }
            if game.has(.dialogue) { percent(L10n.voices, player(.dialogue)) }
            flag(L10n.headphones, .headphones)
        } else { playerHint }
        toggle(L10n.quiet, selection(.quiet)).help(L10n.quietNote)
        if editor.preferences[.quiet] == 1 { note(L10n.quietNote) }
    }

    @ViewBuilder private var interface: some View {
        if fx.interfaceSizing {
            scale
            note(L10n.hudHelp)
        }
        if let game = editor.player {
            if game.has(.opacity) { percent(L10n.opacity, player(.opacity)) }
            Divider()
            flag(L10n.subtitles, .subtitles)
            flag(L10n.tips, .tips)
            flag(L10n.tutorial, .tutorial)
            flag(L10n.guide, .guide)
            flag(L10n.target, .target)
        } else { playerHint }
    }

    private func axes(_ title: String, _ x: PlayerKey, _ y: PlayerKey) -> some View {
        row(title) {
            HStack(spacing: 28) {
                Toggle("X", isOn: enabled(player(x))).disabled(editor.player?.has(x) != true)
                Toggle("Y", isOn: enabled(player(y))).disabled(editor.player?.has(y) != true)
            }.toggleStyle(.checkbox)
        }
    }

    @ViewBuilder private var controls: some View {
        percent(L10n.sensitivity, selection(.sensitivity), range: 25...400, step: 25)
        toggle(L10n.acceleration, selection(.acceleration))
        if let game = editor.player {
            if game.has(.camera) { percent(L10n.camera, player(.camera)) }
            flag(L10n.recenter, .recenter)
            DisclosureGroup(L10n.invert) {
                VStack(spacing: 6) {
                    axes(L10n.mainCamera, .invertX, .invertY)
                    axes(L10n.bow, .bowX, .bowY)
                    axes(L10n.firstBow, .firstX, .firstY)
                    axes(L10n.heroView, .heroX, .heroY)
                }.padding(.top, 8)
            }
        } else { playerHint }
        Divider()
        picker(L10n.keyNames, selection(.keyNames), [L10n.systemLayout, L10n.usLayout])
        toggle(L10n.contextKeys, selection(.contextKeys))
        note(L10n.contextHelp)
        if editor.preferences[.contextKeys] == 1 {
            VStack(alignment: .leading, spacing: 6) {
                switch editor.contextStatus {
                case .standard: note(L10n.contextStandard)
                case .available: note(L10n.contextReady)
                case .needsAccess:
                    HStack(spacing: 10) {
                        note(L10n.contextAccess)
                        Button(L10n.contextGrant) { GameFunctionKeys.requestAccess() }
                            .controlSize(.small).fixedSize()
                    }
                }
            }
            .onAppear { editor.refreshAccess() }
            .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
                editor.refreshAccess()
            }
        }
        Divider()
        HStack(spacing: 28) {
            flag(L10n.vibration, .vibration)
            Button(L10n.controller) { save(controller: true) }.help(L10n.controllerHelp)
        }
    }

    @ViewBuilder private var metrics: some View {
        Text(L10n.performance).fontWeight(.medium)
        Picker(L10n.performance, selection: selection(.overlay)) {
            Text(L10n.hide).tag(0)
            Text(L10n.counters).tag(1)
            Text(L10n.graphMode).tag(2)
        }.labelsHidden().pickerStyle(.segmented).controlSize(.large)
        if fx.version >= 2 {
            picker(L10n.graphTarget, selection(.target), ["60 FPS", "120 FPS"])
                .disabled(editor.preferences[.overlay] != 2)
            note(L10n.graphHelp)
            Divider()
            note(L10n.graphLegend(editor.preferences[.target] == 1 ? 10 : 20))
            note(L10n.gpuHelp)
        } else { note(L10n.legacyGraph) }
    }

    @ViewBuilder private var contents: some View {
        switch editor.page {
        case .screen: display
        case .graphics: graphics
        case .metal: metal
        case .audio: sound
        case .hud: interface
        case .controls: controls
        case .metrics: metrics
        }
    }

    private func save(controller: Bool = false) {
        do {
            try model.apply(editor)
            dismiss()
            if controller { model.play(configure: true) }
        } catch { editor.error = error.localizedDescription }
    }

    private var navigation: some View {
        VStack(alignment: .leading, spacing: 5) {
            Text(L10n.settings).font(.system(size: 17, weight: .semibold, design: .serif))
                .padding(.leading, 12).padding(.bottom, 15)
            ForEach(SettingsPage.allCases, id: \.self) { page in
                let selected = editor.page == page
                Button { editor.page = page } label: {
                    HStack(spacing: 10) {
                        Image(systemName: page.symbol).frame(width: 19)
                        Text(page.title).fontWeight(selected ? .semibold : .regular)
                        Spacer(minLength: 0)
                    }
                    .foregroundStyle(selected ? gold : ivory).padding(.horizontal, 12).frame(height: 37)
                    .background(selected ? gold.opacity(0.13) : Color.clear, in: RoundedRectangle(cornerRadius: 9))
                    .contentShape(Rectangle())
                }.buttonStyle(.plain).accessibilityAddTraits(selected ? .isSelected : [])
            }
            Spacer()
            Text(model.testing ? L10n.testProfile : L10n.mainProfile)
                .font(.system(size: 12)).foregroundStyle(muted).padding(.leading, 12)
        }
        .padding(.horizontal, 14).padding(.top, 31).padding(.bottom, 28).frame(width: 211)
        .background(.black.opacity(0.19))
    }

    private var actions: some View {
        HStack(spacing: 15) {
            Button(L10n.resetPort) { editor.confirmingReset = true }.buttonStyle(.plain).foregroundStyle(muted)
                .confirmationDialog(L10n.resetDetail, isPresented: $editor.confirmingReset, titleVisibility: .visible) {
                    Button(L10n.reset) { editor.preferences.reset() }
                    Button(L10n.cancel, role: .cancel) {}
                }
            Spacer()
            Button(L10n.cancel) { dismiss() }.keyboardShortcut(.cancelAction)
            Button { save() } label: {
                Text(L10n.save).fontWeight(.semibold).foregroundStyle(forest)
                    .frame(width: 116, height: 32).background(gold, in: RoundedRectangle(cornerRadius: 9))
                    .contentShape(Rectangle())
            }.buttonStyle(.plain).keyboardShortcut(.defaultAction)
                .disabled(model.active)
        }.padding(.horizontal, 28).frame(height: 66)
    }

    var body: some View {
        HStack(spacing: 0) {
            navigation
            Divider()
            VStack(spacing: 0) {
                HStack {
                    Text(editor.page.title).font(.system(size: 24, weight: .semibold, design: .serif))
                    Spacer()
                    if editor.page != .metal && editor.page != .metrics { playerPicker }
                }.frame(height: 32).padding(.horizontal, 28).padding(.top, 25).padding(.bottom, 15)
                ScrollView {
                    VStack(alignment: .leading, spacing: editor.page == .controls ? 7 : 11) { contents }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.horizontal, 28).padding(.top, 5).padding(.bottom, 18)
                }.id(editor.page)
                Divider()
                actions
            }
        }
        .frame(width: 788, height: 526).background(forest).foregroundStyle(ivory)
        .preferredColorScheme(.dark).tint(gold).disabled(model.busy)
        .interactiveDismissDisabled(model.busy)
        .alert(L10n.failedSave, isPresented: Binding(get: { editor.error != nil },
            set: { if !$0 { editor.error = nil } })) {
                Button(L10n.ok) { editor.error = nil }
            } message: { Text(editor.error ?? "") }
    }
}
