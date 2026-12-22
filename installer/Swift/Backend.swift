import Foundation

// Only these fields cross the local, newline-delimited installer protocol.
// Unknown fields in a newer recipe remain private to the bundled Python tools.
struct ToolCheck: Decodable, Sendable {
    let label: String
    let ok: Bool
}

struct InstallSource: Decodable, Sendable {
    let path: String?
}

struct PendingJob: Decodable, Sendable {
    let jobId: String
    let source: InstallSource?
    let destination: String
    let stage: String
    let canResume: Bool
    var log: String?
    var error: Diagnostic?
}

struct CatalogGame: Decodable, Sendable {
    let id: String
    let state: String
    let installation: String
    var detail: String?
    var managedSource: String?
    var buildLog: String?
    var updateAvailable: Bool?
    var recoverableJobs: [PendingJob]?
}

struct Candidate: Decodable, Sendable {
    let installable: Bool
    let contentRoot: String?
    let diagnostics: [Diagnostic]?
}

struct Diagnostic: Decodable, Sendable {
    var code: String?
    var message: String?
    var path: String?
}

struct DiskSpace: Decodable, Sendable {
    let freeBytes: Int64
    let requiredBytes: Int64
    let enough: Bool
}

struct Reply: Decodable, Sendable {
    var pid: Int32?
    var ready: Bool?
    var checks: [ToolCheck]?
    var games: [CatalogGame]?
    var candidates: [Candidate]?
    var diagnostics: [Diagnostic]?
    var state: String?
    var destination: DiskSpace?

    enum Keys: String, CodingKey { case pid, ready, checks, games, candidates, diagnostics, state, destination }
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: Keys.self)
        pid = try c.decodeIfPresent(Int32.self, forKey: .pid)
        ready = try c.decodeIfPresent(Bool.self, forKey: .ready)
        checks = try c.decodeIfPresent([ToolCheck].self, forKey: .checks)
        games = try c.decodeIfPresent([CatalogGame].self, forKey: .games)
        candidates = try c.decodeIfPresent([Candidate].self, forKey: .candidates)
        diagnostics = try c.decodeIfPresent([Diagnostic].self, forKey: .diagnostics)
        state = try c.decodeIfPresent(String.self, forKey: .state)
        // Preflight sends a space report. Install and adopt return a path instead.
        destination = try? c.decode(DiskSpace.self, forKey: .destination)
    }
}

struct InstallEvent: Decodable, Sendable {
    let kind: String
    var stage: String?
    var message: String?
    var text: String?
    var fraction: Double?
    var jobId: String?
    var result: Reply?
    var diagnostic: Diagnostic?
}

struct InstallerFailure: LocalizedError, Sendable {
    let code: String
    let detail: String
    var errorDescription: String? { detail }
}

struct InstallerBackend: Sendable {
    let resources: URL
    let storage: URL

    static var bundled: Self {
        let support = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/Fable TLC Installer/games", isDirectory: true)
        return Self(resources: Bundle.main.resourceURL!, storage: support)
    }

    private func environment() -> [String: String] {
        let system = ProcessInfo.processInfo.environment
        var env = system.filter { ["HOME", "CFFIXED_USER_HOME", "USER", "LOGNAME", "TMPDIR", "LANG",
                                    "LC_ALL", "LC_CTYPE", "DEVELOPER_DIR", "SHELL", "PATH_LOCALE",
                                    "CLANG_MODULE_CACHE_PATH", "SWIFT_MODULECACHE_PATH"].contains($0.key) }
        env["PATH"] = resources.appendingPathComponent("python/bin").path + ":/usr/bin:/bin:/usr/sbin:/sbin"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONNOUSERSITE"] = "1"
        return env
    }

    func request(_ action: String, paths: [String: String] = [:],
                 events: (@MainActor @Sendable (InstallEvent) -> Void)? = nil) async throws -> Reply {
        try await Task.detached(priority: .userInitiated) {
            let fm = FileManager.default
            try fm.createDirectory(at: storage, withIntermediateDirectories: true)
            let tool = resources.appendingPathComponent("kit/tools/library.py")
            var parameters: [String: Any] = paths
            parameters["action"] = action
            parameters["game"] = "fable-tlc"
            parameters["needsRust"] = false
            let payload = try JSONSerialization.data(withJSONObject: parameters)
            let child = Process()
            child.executableURL = resources.appendingPathComponent("python/bin/python3")
            child.currentDirectoryURL = resources.appendingPathComponent("kit", isDirectory: true)
            child.arguments = ["-u", tool.path, "--storage", storage.path,
                               "--request", String(decoding: payload, as: UTF8.self)]
            child.environment = environment()
            child.standardInput = FileHandle.nullDevice
            let output = Pipe()
            child.standardOutput = output
            child.standardError = output
            let reader = output.fileHandleForReading
            defer { try? reader.close() }
            // Progress delivery hops between executors. A synchronous wait
            // on a different worker's run loop can stall after the tool exits.
            // Subscribe before launch and buffer an early exit until the last
            // JSON line is drained. EOF can also arrive before the exit status.
            let (exits, status) = AsyncStream<Int32>.makeStream(bufferingPolicy: .bufferingOldest(1))
            child.terminationHandler = { process in
                status.yield(process.terminationStatus)
                status.finish()
            }
            try child.run()
            let decoder = JSONDecoder()
            var pending = Data()
            var reply: Reply?
            var failure: InstallerFailure?
            var lastLine = ""
            // A non-JSON warning or a write split across pipe reads must never
            // discard the final result or leave the compiler waiting on stdout.
            while true {
                let chunk = reader.availableData
                if chunk.isEmpty && pending.isEmpty { break }
                if chunk.isEmpty { pending.append(10) } else { pending.append(chunk) }
                while let end = pending.firstIndex(of: 10) {
                    let line = pending[..<end]
                    pending.removeSubrange(...end)
                    if line.isEmpty { continue }
                    guard let event = try? decoder.decode(InstallEvent.self, from: line) else {
                        lastLine = String(decoding: line.prefix(512), as: UTF8.self)
                        continue
                    }
                    switch event.kind {
                    case "result": reply = event.result
                    case "error":
                        failure = InstallerFailure(code: event.diagnostic?.code ?? "install",
                            detail: event.diagnostic?.message ?? event.message ?? "Installation failed")
                    default:
                        if let events { await events(event) }
                    }
                }
            }
            var iterator = exits.makeAsyncIterator()
            let exitStatus = await iterator.next()
            if let failure { throw failure }
            guard exitStatus == 0, let reply else {
                throw InstallerFailure(code: "protocol", detail: lastLine.isEmpty
                    ? "The installer stopped before completing the request." : lastLine)
            }
            return reply
        }.value
    }
}
