import AppKit
import SwiftUI

private let support = fm.homeDirectoryForCurrentUser.file("Library/Application Support")
private let library = support.file("Fable TLC Launcher")
private let packs = library.file("Language Packs")
// The installed launcher replaces the earlier standalone shortcut. Carry
// over player choices as read-only fallbacks, never a build or a game path.
// An explicit choice in this installation always wins.
func standaloneChoices(_ source: [String: Any]) -> [String: Any] {
    var values: [String: Any] = [:]
    for key in ["text", "voice", "editor.player", "editor.testPlayer"] {
        if let value = source[key] as? String { values[key] = value }
    }
    if let value = source["separateProfile"] as? Bool { values["separateProfile"] = value }
    return values
}

private let defaults: UserDefaults = {
    let store = UserDefaults.standard
    if Bundle.main.bundleIdentifier == "dev.fablerecomp.tlc.configure",
       let previous = store.persistentDomain(forName: "dev.fablerecomp.tlc.launcher") {
        store.register(defaults: standaloneChoices(previous))
    }
    return store
}()

@MainActor
final class Launcher: ObservableObject {
    @Published var install: Installation?
    @Published var catalog = [LanguagePack]()
    @Published var text = defaults.string(forKey: "text") ?? english
    @Published var voice = defaults.string(forKey: "voice") ?? english
    @Published var testing = defaults.bool(forKey: "separateProfile")
    @Published var settings: EngineEdit?
    @Published var current: EngineSettings?
    @Published var resolution = ""
    @Published var maxScale = 300
    @Published var hero = ""
    @Published var busy = false
    @Published var message: String?
    @Published var artwork: NSImage?
    @Published var active = false
    private var running: NSRunningApplication?
    private let functionKeys = GameFunctionKeys()
    private var overlay: URL?
    private let testRoot: URL?
    var profile: URL {
        testRoot ?? (testing ? library.file("Test Profile") : support.file("Fable TLC"))
    }
    private var heroKey: String { testing ? "editor.testPlayer" : "editor.player" }
    var gameRunning: Bool {
        !NSRunningApplication.runningApplications(withBundleIdentifier: "dev.fablerecomp.tlc").isEmpty
    }

    init(nearby: URL = Bundle.main.bundleURL.deletingLastPathComponent(), testRoot: URL? = nil) {
        self.testRoot = testRoot
        if let game = Installation.locate(beside: nearby, saved: defaults.string(forKey: "installation")) {
            select(game)
        }
        active = gameRunning
    }

    func select(_ game: Installation) {
        do {
            catalog = try game.catalog(extra: packs)
            install = game
            artwork = Cover.woodland == nil ? NSImage(contentsOf: game.art) : nil
            if !catalog.contains(where: { $0.id == text && !$0.text.isEmpty }) { text = english }
            if !catalog.contains(where: { $0.id == voice && !$0.audio.isEmpty }) { voice = english }
            refreshSummary()
        } catch { message = error.localizedDescription }
    }

    func folder(_ title: String, prompt: String) -> URL? {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        panel.message = title
        panel.prompt = prompt
        return panel.runModal() == .OK ? panel.url : nil
    }

    func changeGame() {
        guard let url = folder(L10n.chooseInstall, prompt: L10n.choose) else { return }
        do {
            let game = try Installation(url)
            select(game)
            defaults.set(game.root.path, forKey: "installation")
        } catch { message = error.localizedDescription }
    }

    func addPack(to editor: EngineEdit) {
        guard let game = install,
              let dir = folder(L10n.choosePack,
                               prompt: L10n.add) else { return }
        let alert = NSAlert()
        alert.messageText = L10n.packName
        alert.informativeText = L10n.packInstructions
        let field = NSTextField(string: "")
        field.placeholderString = L10n.russianLabel
        field.frame = NSRect(x: 0, y: 0, width: 270, height: 24)
        alert.accessoryView = field
        alert.window.initialFirstResponder = field
        alert.addButton(withTitle: L10n.add)
        alert.addButton(withTitle: L10n.cancel)
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        let name = field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !catalog.contains(where: { $0.id.localizedCaseInsensitiveCompare(name) == .orderedSame }) else {
            editor.error = L10n.duplicateName
            return
        }
        busy = true
        Task {
            defer { busy = false }
            do {
                let pack = try await Task.detached {
                    let pack = try LanguagePack(name, dir)
                    try pack.install(in: packs)
                    return pack
                }.value
                select(game)
                if !pack.text.isEmpty { editor.text = name }
                if !pack.audio.isEmpty { editor.voice = name }
            } catch { editor.error = error.localizedDescription }
        }
    }

    func showSaves() {
        let url = profile.file(GameProfile.directory)
        do {
            try url.makeDirectory()
            NSWorkspace.shared.open(url)
        } catch { message = error.localizedDescription }
    }

    func refresh() {
        active = gameRunning
        functionKeys.update()
        if let app = running, app.isTerminated {
            if functionKeys.unavailable { message = L10n.contextFail }
            functionKeys.stop()
            running = nil
            if let dir = overlay { try? fm.removeItem(at: dir) }
            overlay = nil
            NSApp.unhide(nil)
            NSApp.activate(ignoringOtherApps: true)
        }
    }

    func refreshSummary() {
        resolution = ""
        maxScale = 300
        hero = ""
        current = nil
        guard let game = install else { return }
        current = try? EngineSettings(profile: profile, support: .detect(app: game.game), testing: testing)
        guard let files = try? GameProfile.files(in: profile) else { return }
        let last = defaults.string(forKey: heroKey)
        let selected = files.count == 1 ? files.first :
            files.first { $0.deletingLastPathComponent().lastPathComponent == last }
        guard let url = selected, let player = try? GameProfile(root: profile, file: url) else { return }
        hero = player.name
        resolution = player.mode?.title ?? L10n.otherMode
        maxScale = player.mode?.maxScale ?? 300
    }

    func showSettings(_ page: SettingsPage = .screen) {
        guard let game = install, !gameRunning, !busy else { return }
        do {
            let prefs = try EngineSettings(profile: profile, support: .detect(app: game.game), testing: testing)
            settings = EngineEdit(prefs, root: profile, player: hero, text: text, voice: voice, page: page)
        } catch { message = error.localizedDescription }
    }

    func apply(_ editor: EngineEdit) throws {
        guard !gameRunning && !busy, profile.real.path == editor.root.real.path else {
            throw Problem(L10n.quitFirst)
        }
        try editor.preferences.save(player: editor.player)
        if let player = editor.player { defaults.set(player.name, forKey: heroKey) }
        text = editor.text
        voice = editor.voice
        defaults.set(text, forKey: "text")
        defaults.set(voice, forKey: "voice")
        defaults.set(testing, forKey: "separateProfile")
        refreshSummary()
    }

    func play(configure: Bool = false) {
        guard !busy else { return }
        if let current = NSRunningApplication.runningApplications(withBundleIdentifier: "dev.fablerecomp.tlc").first {
            current.activate(options: [])
            return
        }
        guard let game = install,
              let words = catalog.first(where: { $0.id == text }),
              let audio = catalog.first(where: { $0.id == voice }) else { return }
        let app = game.game
        let session = Session(installation: game, app: app,
                              profile: profile, text: words, audio: audio)
        busy = true
        Task {
            defer { busy = false }
            do {
                let prefs = try EngineSettings(profile: session.profile, support: .detect(app: app), testing: testing)
                var useKeys = !configure && prefs[.contextKeys] == 1
                if useKeys && GameFunctionKeys.status == .needsAccess {
                    let alert = NSAlert()
                    alert.messageText = L10n.contextKeys
                    alert.informativeText = L10n.contextAccess
                    alert.addButton(withTitle: L10n.contextGrant)
                    alert.addButton(withTitle: L10n.contextSkip)
                    alert.addButton(withTitle: L10n.cancel)
                    switch alert.runModal() {
                    case .alertFirstButtonReturn:
                        GameFunctionKeys.requestAccess()
                        return
                    case .alertSecondButtonReturn: useKeys = false
                    default: return
                    }
                }
                var env = try session.environment(in: library.file("Sessions"), filteredShadows: prefs[.softShadows] == 1,
                                                  quietPlayback: prefs[.quiet] == 1)
                if configure {
                    env["FABLE_EDIT_GAMEPAD"] = "1"
                } else {
                    env.merge(prefs.environment()) { _, new in new }
                }
                let options = NSWorkspace.OpenConfiguration()
                options.environment = env
                options.arguments = configure ? ["--configure"] : []
                options.createsNewApplicationInstance = true
                defaults.set(text, forKey: "text")
                defaults.set(voice, forKey: "voice")
                defaults.set(testing, forKey: "separateProfile")
                overlay = env["RECOMP_MODS_DIR"].map { URL(fileURLWithPath: $0) }
                running = try await NSWorkspace.shared.openApplication(at: session.app, configuration: options)
                if useKeys, let app = running { functionKeys.follow(app) }
                active = true
                NSApp.hide(nil)
            } catch {
                if let dir = overlay { try? fm.removeItem(at: dir) }
                overlay = nil
                message = error.localizedDescription
            }
        }
    }
}

private final class HoverState: ObservableObject {
    @Published var active = false
}

struct LauncherRow: View {
    let title: String
    let icon: String
    let detail: String
    let action: () -> Void
    @StateObject private var hover = HoverState()

    var body: some View {
        Button(action: action) {
            HStack(spacing: 15) {
                Image(systemName: icon).font(.system(size: 18, weight: .medium))
                    .foregroundStyle(gold).frame(width: 24)
                VStack(alignment: .leading, spacing: 4) {
                    Text(title).font(.system(size: 15, weight: .medium))
                    Text(detail).font(.system(size: 12.5)).foregroundStyle(muted)
                        .lineLimit(1).truncationMode(.tail)
                }
                Spacer(minLength: 4)
                Image(systemName: "chevron.right").font(.system(size: 11, weight: .semibold))
                    .foregroundStyle(hover.active ? gold : muted)
            }
            .padding(.horizontal, 12).frame(height: 60)
            .background(hover.active ? gold.opacity(0.08) : .clear, in: RoundedRectangle(cornerRadius: 9))
            .contentShape(Rectangle())
        }.buttonStyle(.plain).onHover { hover.active = $0 }
    }
}

struct MainPanel: View {
    @ObservedObject var model: Launcher
    private var prefs: EngineSettings? { model.current }

    private var screen: String {
        let mode = [L10n.windowed, L10n.borderless, L10n.fullscreen][prefs?[.mode] ?? 0]
        var info = [model.resolution, mode]
        if prefs?[.softShadows] == 1 { info.append(L10n.pcf) }
        return info.filter { !$0.isEmpty }.joined(separator: "  ·  ")
    }

    private var effect: String {
        guard let prefs else { return "Metal" }
        var result = [L10n.noScaler, "Spatial", "Temporal"][prefs.activeScaler]
        if prefs.activeScaler != 0 { result += ["", " " + L10n.scale133, " " + L10n.scale150, " 2×"][prefs[.factor]] }
        return result + "  ·  " + (prefs.generatesFrames ? L10n.frameSummary : L10n.noGeneration)
    }

    private var metrics: String {
        guard let prefs else { return L10n.noOverlay }
        return [L10n.noOverlay, L10n.counters,
                prefs[.target] == 1 ? L10n.graph120 : L10n.graph60][prefs[.overlay]]
    }

    private var language: String {
        let words = model.catalog.first { $0.id == model.text }?.label ?? model.text
        let dialogue = model.catalog.first { $0.id == model.voice }?.label ?? model.voice
        let title = words == dialogue ? words : words + " / " + dialogue
        return title + (prefs?[.quiet] == 1 ? "  ·  " + L10n.quiet : "")
    }

    private var interface: String {
        let scale = prefs?.support.interfaceSizing == true ? min(model.maxScale, prefs?[.uiScale] ?? 100) : 100
        let keys = prefs?[.contextKeys] == 1 ? "  ·  " + L10n.contextSummary : ""
        return L10n.scaleUI + "  ·  \(scale)%" + keys
    }

    private var folders: some View {
        Menu {
            if let game = model.install {
                Button(L10n.saveFolder) { model.showSaves() }
                Button(L10n.showInFinder) { NSWorkspace.shared.activateFileViewerSelecting([game.game]) }
                Divider()
            }
            Button(L10n.changeFolder) { model.changeGame() }.disabled(model.active)
        } label: {
            Image(systemName: "ellipsis.circle").font(.system(size: 19))
                .foregroundStyle(muted).frame(width: 30, height: 30)
        }.buttonStyle(.plain).menuIndicator(.hidden)
            .help(L10n.folderActions).accessibilityLabel(L10n.folderActions)
    }

    private var shortcuts: some View {
        VStack(spacing: 0) {
            LauncherRow(title: L10n.screenAndGraphics, icon: "display", detail: screen) {
                model.showSettings(.screen)
            }
            LauncherRow(title: "MetalFX", icon: "square.2.layers.3d", detail: effect) {
                model.showSettings(.metal)
            }
            LauncherRow(title: L10n.soundLanguages, icon: "waveform", detail: language) {
                model.showSettings(.audio)
            }
            LauncherRow(title: L10n.controlsAndHUD, icon: "gamecontroller", detail: interface) {
                model.showSettings(.hud)
            }
            LauncherRow(title: L10n.metrics, icon: "chart.xyaxis.line", detail: metrics) {
                model.showSettings(.metrics)
            }
        }.padding(.horizontal, -9).disabled(model.active)
    }

    private var play: some View {
        Button { model.play() } label: {
            HStack(spacing: 10) {
                if model.busy { ProgressView().controlSize(.small) }
                else { Image(systemName: "play.fill").font(.system(size: 14)) }
                Text(model.active ? L10n.returnToGame : L10n.play)
            }
        }.buttonStyle(FableButton()).keyboardShortcut(.defaultAction)
    }

    var body: some View {
        HStack(spacing: 0) {
            Cover(image: model.artwork).frame(width: 422)
            VStack(alignment: .leading, spacing: 0) {
                HStack {
                    Text(L10n.title).font(.system(size: 26, weight: .semibold, design: .serif))
                    Spacer()
                    folders
                }
                if model.install == nil {
                    Spacer().frame(height: 20)
                    Text(L10n.locateHint).foregroundStyle(muted)
                    Spacer()
                    Button { model.changeGame() } label: { Text(L10n.locate) }.buttonStyle(FableButton())
                } else {
                    HStack(spacing: 12) {
                        Picker(L10n.profileChoice, selection: $model.testing) {
                            Text(L10n.mainProfile).tag(false)
                            Text(L10n.testProfile).tag(true)
                        }.labelsHidden().pickerStyle(.segmented).controlSize(.large).disabled(model.active)
                            .help(L10n.separateHelp).accessibilityLabel(L10n.profileChoice)
                        Button { model.showSaves() } label: {
                            Image(systemName: "folder").font(.system(size: 17)).frame(width: 30, height: 30)
                                .foregroundStyle(gold)
                        }.buttonStyle(.plain).help(L10n.saveFolder).accessibilityLabel(L10n.saveFolder)
                    }.padding(.top, 19)
                    Divider().padding(.top, 20).padding(.bottom, 8)
                    shortcuts
                    Spacer(minLength: 15)
                    play
                }
            }.padding(.horizontal, 34).padding(.top, 39).padding(.bottom, 32)
                .frame(width: 452).foregroundStyle(ivory).disabled(model.busy)
        }
        .frame(width: 874, height: 558)
        .background(forest).preferredColorScheme(.dark)
        .onAppear { model.refreshSummary() }
        .onChange(of: model.testing) {
            defaults.set(model.testing, forKey: "separateProfile")
            model.refreshSummary()
        }
        .onChange(of: model.active) { if !model.active { model.refreshSummary() } }
        .sheet(item: $model.settings, onDismiss: { model.refreshSummary() }) { editor in
            EnginePanel(model: model, editor: editor)
        }
        .alert("Fable Launcher", isPresented: Binding(get: { model.message != nil },
                set: { if !$0 { model.message = nil } })) {
                    Button(L10n.ok) { model.message = nil }
                } message: { Text(model.message ?? "") }
        .onReceive(Timer.publish(every: 1, on: .main, in: .common).autoconnect()) { _ in model.refresh() }
    }
}

#if !LAUNCHER_UI_TEST
@main
struct FableLauncher: App {
    @StateObject private var model = Launcher()
    var body: some Scene {
        Window("Fable Launcher", id: "main") {
            MainPanel(model: model).ignoresSafeArea().background(forest.ignoresSafeArea())
        }.windowStyle(.hiddenTitleBar).windowResizability(.contentSize)
        .commands {
            CommandGroup(replacing: .appSettings) {
                Button(L10n.settings) { model.showSettings() }.keyboardShortcut(",", modifiers: .command)
                    .disabled(model.busy || model.active || model.install == nil || model.settings != nil)
            }
        }
    }
}
#endif
