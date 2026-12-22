import Foundation

// Synthetic FablePro data exercises byte preservation without a player's files.
enum ProfileFixture {
    static func bytes(_ extra: String = "") -> Data {
        var data = Data("FablePro".utf8)
        data += [1,2,3,4,0,0,0,0]
        data.append(contentsOf: "ProfileName \"Fixture\";\r\n".utf8)
        for key in PlayerKey.allCases {
            let value: Int
            switch key {
            case .resolution: value = 14
            case .music: value = 60
            case .dialogue: value = 90
            case .sound: value = 80
            case .opacity: value = 100
            case .refresh, .shadows, .meshes, .textures, .effects: value = 3
            case .camera: value = 50
            case .guide, .vibration, .subtitles, .tips, .tutorial, .target, .recenter: value = 1
            default: value = 0
            }
            data.append(contentsOf: "\(key.rawValue) \(key.write(value));\r\n".utf8)
        }
        data.append(contentsOf: "Unknown 8;\r\n\(extra)SaveGameNames[0] \"".utf8)
        data.append(contentsOf: [0xfe,0xa0,0x93,0xfd])
        data.append(contentsOf: "\";\r\nAssignedInputsPassive[2] CActionInputControl(4,5);\r\n".utf8)
        withUnsafeBytes(of: UInt32(data.count).littleEndian) { data.replaceSubrange(12..<16, with: $0) }
        withUnsafeBytes(of: GameProfile.checksum(data).littleEndian) { data.append(contentsOf: $0) }
        return data
    }

    @discardableResult
    static func seed(_ root: URL, name: String = "Default", extra: String = "") throws -> URL {
        let directory = root.file(GameProfile.directory).file(name)
        try directory.makeDirectory()
        let file = directory.file("Profile.bin")
        try bytes(extra).write(to: file)
        return file
    }

    static func exercise(_ folder: URL) throws {
        func reject(_ action: () throws -> Void) {
            do { try action(); fatalError("invalid or stale edit accepted") } catch { }
        }
        let root = folder.file("Player A")
        let empty = try GameProfile.files(in: root)
        precondition(empty.isEmpty && !root.exists)
        // Python zlib.crc32(b"123456789", 0xffffffff) ^ 0xffffffff
        precondition(GameProfile.checksum(Data("123456789".utf8)) == 0x2dfd2d88)
        let file = try seed(root)
        let other = try seed(root, name: "Player 2")
        let paths = try GameProfile.files(in: root)
        precondition(paths.map(\.path) == [file.path, other.path])
        var game = try GameProfile(root: root, file: file)
        precondition(game.mode?.width == 1920 && game.mode?.height == 1080 && game[.refresh] == 3)
        precondition(game.encoded() == bytes() && !game.changed)
        try game.save()
        precondition(!game.backup.exists)
        for key in PlayerKey.allCases {
            precondition(game.has(key))
            let value = game[key]
            for v in key.limits { precondition(key.read(key.write(v)) == v) }
            game[key] = key.limits.upperBound + 1
            precondition(game[key] == value)
            game[key] = key.limits.lowerBound
            game[key] = value
        }
        precondition(!game.changed)
        for mode in DisplayMode.fixed.indices {
            game[.resolution] = mode
            precondition(game.mode == DisplayMode.fixed[mode])
        }
        let qhd = DisplayMode.fixed[18]
        precondition(qhd.fullHDScale == 133 && qhd.layout(at: 133) == DisplayMode.fixed[14])
        precondition(qhd.layout(at: 200) == DisplayMode.fixed[4])
        precondition(DisplayMode.fixed[19].layout(at: 148) == DisplayMode(width: 1728, height: 1080))
        precondition(DisplayMode.fixed.count == 26 && DisplayMode.fixed[24].fullHDScale == 200)
        precondition(DisplayMode.fixed[24].layout(at: 200) == DisplayMode.fixed[14])
        precondition(DisplayMode.fixed[25].layout(at: 222) == DisplayMode(width: 1728, height: 1080))
        var rows = ""
        for mode in DisplayMode.fixed + [DisplayMode(width: 4112, height: 2580)] {
            for percent in 100...300 {
                let canvas = mode.layout(at: percent)
                precondition(canvas.width <= mode.width && canvas.height <= mode.height)
                rows += "\(mode.width) \(mode.height) \(percent) \(canvas.width) \(canvas.height)\n"
            }
        }
        try Data(rows.utf8).write(to: folder.file("scale-cases.txt"))
        game[.resolution] = 4
        game[.music] = 35
        game[.subtitles] = 0
        game[.opacity] = 88
        let first = game.encoded()
        try game.save()
        let saved = try GameProfile(root: root, file: file)
        precondition(saved[.resolution] == 4 && saved[.music] == 35 && saved[.opacity] == 88 &&
                     saved[.subtitles] == 0 && saved.original == first)
        let before = try Data(contentsOf: game.backup)
        let otherBytes = try Data(contentsOf: other)
        precondition(before == bytes() && before == otherBytes)
        reject { try game.save() }
        var undo = saved
        undo[.resolution] = 14
        undo[.music] = 60
        undo[.subtitles] = 1
        undo[.opacity] = 100
        precondition(undo.encoded() == before)
        for broken in [Data(), Data(before.dropLast()), Data(before.dropFirst()), bytes("Resolution 19;\r\n")] {
            try broken.write(to: file)
            reject { _ = try GameProfile(root: root, file: file) }
        }
        try before.write(to: file)
        let linked = root.file("linked")
        try fm.linkItem(at: file, to: linked)
        reject { _ = try GameProfile(root: root, file: file) }
        let symlink = root.file(GameProfile.directory).file("Alias")
        try fm.createSymbolicLink(at: symlink, withDestinationURL: other.deletingLastPathComponent())
        reject { _ = try GameProfile(root: root, file: symlink.file("Profile.bin")) }
        print("PASS 26 modes, 28 profile fields, exact byte round trip, backup, two players, malformed input, links and stale writes")
    }
}
