import AppKit
import SwiftUI

enum InstallPage { case source, working, interrupted, ready }
enum WorkStep: Int, CaseIterable {
    case check, copy, build, finish
}

struct BuildProgress {
    var step: WorkStep = .check
    var started = Date()
    var fraction: Double?
    var count: (Int, Int)?
    var task = ""
    var translatedModules = 0
    var lastPhase = ""
    var jobID: String?
    var lastLines = [String]()

    mutating func receive(_ event: InstallEvent) {
        switch event.kind {
        case "stage":
            if let job = event.jobId { jobID = job }
            task = event.stage ?? ""
            let phase: WorkStep
            switch task {
            case "copying" where event.jobId == nil: phase = .copy
            case "building": phase = .build
            case "packaging", "publishing", "cleaning", "complete": phase = .finish
            default: phase = .check
            }
            // The input is fingerprinted again after copying.
            if phase.rawValue >= step.rawValue || task == "fingerprinting" {
                fraction = nil
                count = nil
            }
            if phase.rawValue > step.rawValue { step = phase }
        case "progress":
            if let value = event.fraction, step == .copy { fraction = max(0, min(1, value)) }
        case "log":
            guard let text = event.text, !text.isEmpty else { return }
            if step == .build && count == nil && text.contains("[phase]") {
                let fields = text.split(whereSeparator: { $0.isWhitespace })
                if fields.count >= 2 && fields[0] == "[phase]" {
                    lastPhase = String(fields[1])
                    if lastPhase == "write" { translatedModules += 1 }
                }
            }
            if step == .build, text.first == "[", let end = text.firstIndex(of: "]") {
                let parts = text[text.index(after: text.startIndex)..<end].split(separator: "/")
                if parts.count == 2, let current = Int(parts[0]), let total = Int(parts[1]),
                   total > 0, (0...total).contains(current) {
                    count = (current, total)
                    fraction = Double(current) / Double(total)
                }
            }
            lastLines.append(String(text.prefix(1024)))
            if lastLines.count > 40 { lastLines.removeFirst(lastLines.count - 40) }
        default: break
        }
    }

    var allowPause: Bool { step != .finish }
}

enum ProblemKind {
    case noGame, unsupported, missing, multiple, overlap, otherFiles, locked, tools, damaged, space
    case interrupted, failure, missingSource, inaccessible, invalidInstall, build, changed, permission
}

struct InstallProblem {
    var kind: ProblemKind
    var detail = ""
}

@MainActor
final class InstallModel: ObservableObject {
    let backend: InstallerBackend
    @Published var page = InstallPage.source
    @Published var language: String
    @Published var source: URL?
    @Published var destination: URL
    @Published var space: DiskSpace?
    @Published var installed: CatalogGame?
    @Published var pending: PendingJob?
    @Published var progress = BuildProgress()
    @Published var problem: InstallProblem?
    @Published var toolIssue: InstallProblem?
    @Published var busy = true
    @Published var pausing = false
    @Published var isUpgrade = false
    @Published var validated = false
    @Published var alert: String?
    @Published var showGuide = false
    private var cancelFile: URL?
    private var hasLoaded = false

    init(backend: InstallerBackend = .bundled, language: String? = nil) {
        self.backend = backend
        let preferred = Bundle.preferredLocalizations(from: ["en", "ru"], forPreferences: Locale.preferredLanguages)
        self.language = language ?? UserDefaults.standard.string(forKey: "InstallerLanguage") ?? preferred.first ?? "en"
        destination = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Applications/fable-tlc")
    }

    var canStart: Bool {
        !busy && page == .source && source != nil && validated && space?.enough == true
            && problem == nil && toolIssue == nil
    }
    var canResume: Bool {
        guard let job = pending, job.canResume, let path = job.source?.path else { return false }
        return !busy && toolIssue == nil && FileManager.default.fileExists(atPath: path)
    }

    func chooseLanguage(_ code: String) {
        language = code
        UserDefaults.standard.set(code, forKey: "InstallerLanguage")
    }

    func start() async {
        guard !hasLoaded else { return }
        hasLoaded = true
        await refresh()
    }

    private func tools() async throws {
        let reply = try await backend.request("check")
        let failures = (reply.checks ?? []).filter { !$0.ok }.map(\.label)
        guard reply.ready != true || !failures.isEmpty else { toolIssue = nil; return }
        toolIssue = InstallProblem(kind: .tools, detail: failures.joined(separator: ", "))
    }

    private func catalog() async throws -> CatalogGame {
        let result = try await backend.request("catalog")
        guard let game = result.games?.first(where: { $0.id == "fable-tlc" }) else {
            throw InstallerFailure(code: "catalog", detail: "Missing Fable TLC profile")
        }
        return game
    }

    func refresh() async {
        guard page != .working else { return }
        busy = true
        defer { busy = false }
        problem = nil
        installed = nil
        pending = nil
        isUpgrade = false
        page = .source
        do {
            try await tools()
            let game = try await catalog()
            destination = URL(fileURLWithPath: game.installation)
            if game.state == "busy" {
                problem = .init(kind: .locked)
                return
            }
            if game.state == "unavailable" {
                problem = .init(kind: .damaged, detail: game.detail ?? "")
                return
            }
            if game.state == "ready" { installed = game }
            if let job = game.recoverableJobs?.last(where: { $0.canResume }) {
                show(job)
            } else if installed != nil {
                page = .ready
            } else if let source {
                await verify(source)
            }
        } catch { problem = issue(error) }
    }

    private func show(_ job: PendingJob) {
        pending = job
        source = job.source?.path.map { URL(fileURLWithPath: $0) }
        destination = URL(fileURLWithPath: job.destination)
        page = .interrupted
        if let source, FileManager.default.fileExists(atPath: source.path) {
            if job.stage == "failed", let error = job.error {
                problem = issue(InstallerFailure(code: error.code ?? "install", detail: error.message ?? ""))
            } else {
                problem = .init(kind: .interrupted)
            }
        } else {
            problem = .init(kind: .missingSource, detail: job.source?.path ?? "")
        }
    }

    func select(_ url: URL) async {
        guard !busy, page == .source, !isUpgrade else { return }
        busy = true
        defer { busy = false }
        let folder = url.lastPathComponent.lowercased() == "fable.exe" ? url.deletingLastPathComponent() : url
        pending = nil
        await verify(folder.standardizedFileURL.resolvingSymlinksInPath())
    }

    private func verify(_ folder: URL) async {
        source = folder
        space = nil
        problem = nil
        validated = false
        do {
            let inspection = try await backend.request("inspect", paths: ["source": folder.path])
            let choices = inspection.candidates ?? []
            let valid = choices.filter { $0.installable }
            guard valid.count <= 1 else { problem = .init(kind: .multiple); return }
            guard let choice = valid.first, let root = choice.contentRoot else {
                let diagnostic = choices.first?.diagnostics?.first ?? inspection.diagnostics?.first
                if choices.isEmpty && diagnostic == nil {
                    problem = .init(kind: .noGame)
                } else if diagnostic?.code == "required_artifact_missing" {
                    problem = .init(kind: .missing, detail: diagnostic?.path ?? "")
                } else {
                    problem = .init(kind: .unsupported, detail: diagnostic?.path ?? "Fable.exe")
                }
                return
            }
            source = URL(fileURLWithPath: root, isDirectory: true)
            validated = true
            try await preflight()
        } catch { problem = issue(error) }
    }

    func changeDestination(_ parent: URL) async {
        guard !busy, page == .source, !isUpgrade else { return }
        busy = true
        defer { busy = false }
        let base = parent.standardizedFileURL.resolvingSymlinksInPath()
        destination = base.lastPathComponent.lowercased() == "fable-tlc" ? base : base.appendingPathComponent("fable-tlc")
        if validated {
            do { try await preflight() } catch { problem = issue(error) }
        }
    }

    private func preflight() async throws {
        guard let source else { return }
        space = nil
        problem = nil
        let from = source.resolvingSymlinksInPath().path
        let to = destination.resolvingSymlinksInPath().path
        let managed = isUpgrade && installed?.managedSource == from && installed?.installation == to
        if !managed && (from == to || to.hasPrefix(from + "/") || from.hasPrefix(to + "/")) {
            problem = .init(kind: .overlap)
            return
        }
        let fm = FileManager.default
        if !managed && fm.fileExists(atPath: to) {
            let names = try fm.contentsOfDirectory(atPath: to)
            if names.contains(where: { $0 != ".DS_Store" && $0 != ".recomp-toolkit" }) {
                problem = .init(kind: .otherFiles)
                return
            }
        }
        let result = try await backend.request("preflight", paths: ["source": from, "destination": to])
        guard let report = result.destination else { problem = .init(kind: .inaccessible); return }
        space = report
        if !report.enough { problem = .init(kind: .space) }
    }

    func adopt(_ url: URL) async {
        guard !busy, page != .working else { return }
        busy = true
        let folder = url.pathExtension == "app" ? url.deletingLastPathComponent() : url
        do {
            _ = try await backend.request("adopt", paths: ["destination": folder.path])
            await refresh()
            if installed != nil { page = .ready }
        } catch {
            alert = copy.describe(.init(kind: .invalidInstall, detail: error.localizedDescription))
        }
        busy = false
    }

    func prepareUpgrade() async {
        guard !busy, let game = installed, let original = game.managedSource else { return }
        busy = true
        isUpgrade = true
        page = .source
        destination = URL(fileURLWithPath: game.installation)
        await verify(URL(fileURLWithPath: original))
        busy = false
    }

    // Called after the user confirms discarding this job. The bundled
    // helper validates the owner token and refuses an active publication.
    func startOver() async {
        guard !busy, page == .interrupted else { return }
        busy = true
        defer { busy = false }
        if let job = pending {
            do {
                _ = try await backend.request("delete_job", paths: ["jobId": job.jobId])
            } catch {
                alert = copy.describe(issue(error))
                return
            }
        }
        progress = BuildProgress()
        source = nil
        validated = false
        pending = nil
        isUpgrade = false
        problem = nil
        space = nil
        page = installed == nil ? .source : .ready
    }

    func install(resume: Bool = false) async {
        guard resume ? (canResume && page == .interrupted) : canStart, let source else { return }
        busy = true
        progress = BuildProgress()
        let marker = backend.storage.appendingPathComponent("pause-\(UUID().uuidString)")
        cancelFile = marker
        page = .working
        pausing = false
        problem = nil
        defer {
            if pausing { try? FileManager.default.removeItem(at: marker) }
            cancelFile = nil
            busy = false
            pausing = false
        }
        var paths = ["source": source.path, "destination": destination.path, "cancelFile": marker.path]
        if resume { paths["jobId"] = pending?.jobId }
        do {
            let result = try await backend.request("install", paths: paths) { [weak self] event in
                self?.progress.receive(event)
            }
            guard result.state == "ready" else {
                throw InstallerFailure(code: "incomplete", detail: "The build did not finish.")
            }
            let game = try await catalog()
            guard game.state == "ready", game.installation == destination.resolvingSymlinksInPath().path else {
                throw InstallerFailure(code: "catalog", detail: "Could not verify the installed game.")
            }
            installed = game
            pending = nil
            page = .ready
        } catch {
            let game = try? await catalog()
            let jobID = progress.jobID ?? paths["jobId"]
            if let job = game?.recoverableJobs?.last(where: { $0.jobId == jobID && $0.canResume }) {
                show(job)
            } else {
                page = .interrupted
                pending = nil
            }
            if (error as? InstallerFailure)?.code != "cancelled" { problem = issue(error) }
            else if pending == nil { problem = .init(kind: .interrupted) }
        }
    }

    func pause() {
        guard page == .working, progress.allowPause, !pausing, let marker = cancelFile else { return }
        do {
            try Data().write(to: marker, options: .atomic)
            pausing = true
        } catch { alert = error.localizedDescription }
    }

    func play() async {
        guard !busy, let installed else { return }
        busy = true
        defer { busy = false }
        let root = URL(fileURLWithPath: installed.installation).resolvingSymlinksInPath()
        let childID = "dev.fablerecomp.tlc.configure"
        // A launcher started from the CLI can appear behind the installer.
        // Match the exact installation, including when several copies coexist.
        func belongs(_ app: NSRunningApplication) -> Bool {
            !app.isTerminated && app.bundleURL?.deletingLastPathComponent().resolvingSymlinksInPath().path == root.path
        }
        func foreground(_ app: NSRunningApplication) {
            NSApp.yieldActivation(to: app)
            _ = app.activate(from: NSRunningApplication.current, options: [.activateAllWindows])
            NSApp.hide(nil)
        }
        if let launcher = NSRunningApplication.runningApplications(withBundleIdentifier: childID).first(where: belongs) {
            foreground(launcher)
            return
        }
        NSApp.yieldActivation(toApplicationWithBundleIdentifier: childID)
        do {
            let launch = try await backend.request("play")
            if let pid = launch.pid {
                for _ in 0..<120 {
                    if let app = NSRunningApplication(processIdentifier: pid), belongs(app),
                       app.isFinishedLaunching,
                       app.bundleIdentifier == childID || app.bundleIdentifier == "dev.fablerecomp.tlc" {
                        foreground(app)
                        return
                    }
                    try await Task.sleep(nanoseconds: 100_000_000)
                }
            }
            alert = copy("The launcher didn’t open. Open the installation folder in Finder to check it.",
                         "Не удалось открыть лаунчер. Проверьте папку установленной игры в Finder.")
        } catch { alert = copy.describe(issue(error)) }
    }

    private func issue(_ error: Error) -> InstallProblem {
        let code = (error as? InstallerFailure)?.code
        if code == "destination_busy" { return .init(kind: .locked) }
        if code == "source_unavailable" { return .init(kind: .missingSource, detail: source?.path ?? "") }
        if code == "insufficient_space" || code == "disk_safety_reserve" { return .init(kind: .space) }
        if code == "build_failed" { return .init(kind: .build) }
        if code == "source_changed" || code == "job_source_mismatch" || code == "job_recipe_mismatch" {
            return .init(kind: .changed)
        }
        if code == "permission_denied" { return .init(kind: .permission) }
        return .init(kind: .failure, detail: error.localizedDescription)
    }
}
