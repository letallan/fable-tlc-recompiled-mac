import Foundation

@main
struct ExerciseInstaller {
    // Exercise both orderings of pipe EOF and process exit without starting
    // the compiler. Use the same interpreter as the real installation.
    @MainActor static func protocolCheck(_ scratch: URL, resources: URL) async throws {
        alarm(90)
        defer { alarm(0) }
        let fm = FileManager.default
        let mock = scratch.appendingPathComponent("Protocol Tool")
        let python = mock.appendingPathComponent("python/bin/python3")
        let tool = mock.appendingPathComponent("kit/tools/library.py")
        for file in [python, tool] {
            try fm.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
        }
        try fm.createSymbolicLink(at: python, withDestinationURL: resources.appendingPathComponent("python/bin/python3"))
        try #"""
        import json, os, sys, time
        action = json.loads(sys.argv[-1])["action"]
        if action == "error":
            print('{"kind":"error","diagnostic":{"code":"cancelled","message":"paused"}}')
            sys.exit(1)
        if action == "empty":
            sys.exit(0)
        print("warning on stderr", file=sys.stderr)
        for i in range(1024):
            print(json.dumps({"kind":"log", "text":str(i) + "-" * 80}))
        sys.stdout.write('{"kind":"res')
        time.sleep(0.002)
        sys.stdout.write('ult","result":{"state":"ready"}}')
        sys.stdout.flush()
        if action.startswith("eof"):
            os.close(1)
            os.close(2)
            time.sleep(0.02)
            os._exit(5 if action == "eof-fail" else 0)
        """#.write(to: tool, atomically: true, encoding: .utf8)
        let backend = InstallerBackend(resources: mock, storage: scratch.appendingPathComponent("protocol-storage"))
        for index in 0..<32 {
            var count = 0
            let result = try await backend.request(index.isMultiple(of: 2) ? "burst" : "eof") { event in
                precondition(event.kind == "log" && event.text?.hasPrefix("\(count)-") == true)
                count += 1
            }
            precondition(count == 1024 && result.state == "ready")
        }
        for (command, code) in [("eof-fail", "protocol"), ("empty", "protocol"), ("error", "cancelled")] {
            do {
                _ = try await backend.request(command)
                preconditionFailure("Accepted failed command \(command)")
            } catch let err as InstallerFailure {
                precondition(err.code == code)
            }
        }
        print("Verified 32,768 ordered log events, split replies, early EOF and three failure cases")
    }

    @MainActor static func main() async throws {
        let args = CommandLine.arguments
        let scratch = URL(fileURLWithPath: args[1], isDirectory: true)
        let app = URL(fileURLWithPath: args[2], isDirectory: true).standardizedFileURL
        let source = URL(fileURLWithPath: args[3], isDirectory: true).standardizedFileURL
        let fm = FileManager.default
        let home = scratch.appendingPathComponent("home").path + "/"
        let storage = InstallerBackend.bundled.storage
        precondition(storage.path.hasPrefix(home) && !fm.fileExists(atPath: storage.path))
        let backend = InstallerBackend(resources: app.appendingPathComponent("Contents/Resources"), storage: storage)
        if args[4] == "--protocol" {
            try await protocolCheck(scratch, resources: backend.resources)
            return
        }
        let model = InstallModel(backend: backend, language: "en")

        func note(_ text: String) {
            print(text)
            fflush(stdout)
        }

        @MainActor func checked(_ ok: Bool, _ label: String, _ m: InstallModel) throws {
            if !ok {
                let message = (m.toolIssue ?? m.problem).map { m.copy.describe($0) } ?? m.alert ?? "unexpected state"
                throw InstallerFailure(code: "test", detail: label + " — " + message)
            }
            note(label)
        }

        await model.start()
        try checked(model.problem == nil && model.toolIssue == nil && !model.busy && model.page == .source
                    && model.destination.path.hasPrefix(home) && !model.canStart, "Fresh home and CLT", model)
        let empty = scratch.appendingPathComponent("Empty Folder")
        try fm.createDirectory(at: empty, withIntermediateDirectories: false)
        await model.select(empty)
        try checked(model.problem?.kind == .noGame && !model.canStart, "Empty folder rejected", model)
        await model.select(source.appendingPathComponent("Fable.exe"))
        try checked(model.validated && model.canStart && model.source?.path == source.path, "Steam executable accepted", model)
        await model.changeDestination(source)
        try checked(model.problem?.kind == .overlap && !model.canStart, "Source overlap rejected", model)
        let foreign = scratch.appendingPathComponent("Occupied/fable-tlc")
        try fm.createDirectory(at: foreign, withIntermediateDirectories: true)
        try Data([1]).write(to: foreign.appendingPathComponent("keep-me"))
        await model.changeDestination(foreign)
        try checked(model.problem?.kind == .otherFiles && !model.canStart, "Occupied destination rejected", model)
        let root = scratch.appendingPathComponent("My Games")
        try fm.createDirectory(at: root, withIntermediateDirectories: false)
        await model.changeDestination(root)
        try checked(model.canStart && model.destination.lastPathComponent == "fable-tlc", "Destination with spaces verified", model)
        let job = Task { await model.install() }
        while !job.isCancelled && model.page != .interrupted && model.page != .ready {
            if model.page == .working && model.progress.step == .copy {
                model.pause()
                break
            }
            try await Task.sleep(nanoseconds: 20_000_000)
        }
        await job.value
        try checked(model.page == .interrupted && model.canResume && model.logURL != nil
                    && model.problem?.kind == .interrupted, "Paused during copy. Journal and log present", model)
        var retryBackend = backend
        if args[4] == "--full" {
            // Reopen the job from an identical installer in a different folder.
            // Leave the supplied app in place for the post-install update check.
            let relocated = scratch.appendingPathComponent("Moved Installer.app")
            try fm.copyItem(at: app, to: relocated)
            retryBackend = InstallerBackend(resources: relocated.appendingPathComponent("Contents/Resources"),
                                            storage: storage)
            note("Switching to a relocated copy of the installer")
        }
        let retry = InstallModel(backend: retryBackend, language: "ru")
        await retry.start()
        try checked(retry.page == .interrupted && retry.canResume && retry.pending?.jobId == model.pending?.jobId
                    && retry.source == model.source && retry.destination == model.destination, "Reopen in Russian found the same job", retry)
        guard args[4] == "--full" else {
            let protected = retry.destination.appendingPathComponent("independent.txt")
            try Data([2, 0, 3]).write(to: protected)
            await retry.startOver()
            let reopened = InstallModel(backend: backend)
            await reopened.start()
            let bytes = try Data(contentsOf: protected)
            try checked(retry.page == .source && reopened.pending == nil && bytes == Data([2, 0, 3])
                        && fm.fileExists(atPath: source.appendingPathComponent("Fable.exe").path),
                        "Discard removed only the unfinished job, keeping unrelated files", retry)
            return
        }
        let building = Task { await retry.install(resume: true) }
        var previous = ""
        while retry.busy || retry.page == .interrupted && previous.isEmpty {
            try await Task.sleep(nanoseconds: 160_000_000)
            let now = "\(retry.progress.step) \((retry.progress.count?.0 ?? 0) / 25 * 25)"
            if now != previous {
                note(now)
                previous = now
            }
        }
        await building.value
        try checked(retry.page == .ready && retry.installed?.state == "ready" && retry.logURL != nil,
                    "Completed the resumed job and found its log", retry)
        let fresh = InstallModel(backend: backend)
        await fresh.start()
        try checked(fresh.page == .ready && fresh.installed?.updateAvailable == false && fresh.pending == nil,
                    "Original installer reopened the game without a spurious update", fresh)
        await fresh.prepareUpgrade()
        try checked(fresh.isUpgrade && fresh.canStart && fresh.source?.lastPathComponent == "Game Data",
                    "Rebuild preflight from managed Game Data", fresh)
        let other = InstallerBackend(resources: backend.resources, storage: scratch.appendingPathComponent("other"))
        let adopt = InstallModel(backend: other)
        await adopt.start()
        await adopt.adopt(empty)
        try checked(adopt.alert != nil && adopt.installed == nil, "Wrong existing install rejected", adopt)
        adopt.alert = nil
        await adopt.adopt(fresh.destination)
        try checked(adopt.page == .ready && adopt.installed?.installation == fresh.destination.path,
                    "Adopted a completed installation in a separate registry", adopt)
    }
}
