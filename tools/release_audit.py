"""Read-only privacy and game-content checks for the local release builder.

This is a guard against accidentally shipping local files, not a way to
validate arbitrary downloads. Only scan the project's own build products.
"""
from __future__ import annotations

import collections
import getpass
import gzip
import hashlib
import io
import os
from pathlib import Path, PurePosixPath
import platform
import pwd
import re
import stat
import subprocess
import tarfile
import tomllib
import unicodedata
import zipfile


ROOT = Path(__file__).resolve().parents[1]
MAX_MEMBER = 512 * 1024**2
MAX_BYTES = 3 * 1024**3
MAX_COUNT = 120_000
MAX_DEPTH = 5

BLOCKED_PARTS = {
    ".git", ".svn", ".hg", ".ds_store", ".appledouble", "__macosx", ".ssh",
    ".aws", ".gnupg", ".codex", ".env", ".venv", "__pycache__", "local-checkpoints",
    ".recomp-toolkit", "fable the lost chapters", "game data", "fable tlc.app",
    "fable launcher.app", "configure fable the lost chapters.app", "saves",
    "test profile", "language packs", "qaoverlays", "qa-next", ".idea", ".vscode",
    "id_rsa", "id_ed25519", ".netrc", ".npmrc", ".pypirc", "credentials.json",
    "registry.json", "installation.json", "mod-settings.json", "game-path.txt",
    "autosave", "eula.rtf", "steam_appid.txt", ".bash_history", ".zsh_history",
}
BLOCKED_SUFFIXES = {".dmp", ".ips", ".log", ".p12", ".pfx", ".keychain-db", ".mobileprovision",
                    ".orig", ".rej", ".pyc", ".pyo", ".pcm", ".ppm", ".heic", ".appsave",
                    ".wmv", ".big", ".wad", ".bncfg", ".lut", ".qs", ".hs", ".sav", ".cp"}
GAME_SOURCE = re.compile(r"chunk_(?:entries_)?\d+\.c$")
SECRET = re.compile(
    rb"-----BEGIN (?:OPENSSH |RSA |EC |DSA |ENCRYPTED )?PRIVATE KEY-----"
    rb"|(?:gh[pousr]_|github_pat_)[a-zA-Z0-9_]{30,}"
    rb"|(?:sk-proj-|sk-ant-|sk-live-)[a-zA-Z0-9_-]{20,}"
    rb"|xox[baprs]-[a-zA-Z0-9-]{24,}"
    rb"|(?:AKIA|ASIA)[A-Z0-9]{16}"
)
# Do not match the patterns in this source file.
HOME_MARKERS = (b"/" + b"users/", b"/" + b"home/", b"/private/" + b"tmp/",
                b"/private/" + b"var/", b"/var/" + b"folders/", b"c:" + b"\\users\\")
PUBLIC_BREW = b"/" + b"home/linuxbrew/.linuxbrew/"
# Review the complete MIT text before changing this value. This permits the
# public attribution only in the two designated LICENSE files and the
# owner segment of our exact GitHub links in reviewed Markdown. Never
# add a username to a global exception list.
PUBLIC_LICENSE = "d701e00c067c26bd13fa58d4a303dc54c4d190cf667acf2297561c79a21f5252"


class AuditError(ValueError):
    """Report only a category and an ordinal. Never put matched data in reports."""


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def identities(root):
    """Keep local account and author metadata in memory only."""
    account = pwd.getpwuid(os.getuid())
    values = {str(Path.home()), str(root.resolve()), getpass.getuser(), account.pw_name,
              account.pw_gecos.split(",")[0], platform.node(), platform.node().split(".")[0]}
    for key in ("LOGNAME", "USER", "GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL",
                "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
        values.add(os.environ.get(key, ""))
    if (root / ".git").exists():
        for key in ("user.email", "user.name"):
            result = subprocess.run(["git", "config", "--get", key], cwd=root,
                                    text=True, capture_output=True, check=False)
            if result.returncode == 0:
                values.add(result.stdout.strip())
    common = {"runner", "builder", "build", "admin", "user", "root", "codex",
              "macbook", "macbook-pro", "localhost", "localhost.localdomain"}
    return {s.strip() for s in values if len(s.strip()) >= 5 and s.casefold() not in common}


def private_markers(values):
    results = set()
    for value in values:
        if not value:
            continue
        for form in ("NFC", "NFD"):
            word = unicodedata.normalize(form, value)
            for spelling in (word, word.lower(), word.upper(), word.title()):
                for encoding in ("utf-8", "utf-16le", "utf-16be"):
                    results.add(spelling.encode(encoding).lower())
    return sorted(results)


def checked_name(name):
    """Reject paths which extract ambiguously on a typical macOS volume."""
    path = name.removesuffix("/")
    parts = path.split("/")
    if (not path or "\\" in name or ":" in name or any(ord(c) < 32 for c in name)
            or any(bit in ("", ".", "..") or bit != bit.strip() for bit in parts)):
        raise AuditError("unsafe path")
    return unicodedata.normalize("NFC", path).casefold()


def check_link(name, data, names):
    """The release uses only relative sibling links to non-links."""
    try:
        target = data.decode("utf-8")
    except UnicodeError:
        raise AuditError("invalid symbolic link") from None
    checked_name(target)
    peer = str(PurePosixPath(name).parent / target)
    if "/" in target or names.get(peer) != "file":
        raise AuditError("external, dangling or chained symbolic link")


def game_material(root, steam=None):
    spec = tomllib.loads((root / "game.toml").read_text())
    mods = [(spec["game"]["executable"], spec["game"]["sha256"])]
    mods.extend((s["name"], s["sha256"]) for s in spec["modules"]["aux"].values())
    names = {name.casefold() for name, _ in mods}
    hashes = {digest for _, digest in mods}
    # Reject renamed copies, too. Never traverse symlinks into other folders.
    if steam is not None:
        if steam.is_symlink() or not (steam / spec["game"]["executable"]).is_file():
            raise AuditError("expected a Steam folder for the private content check")
        for path in steam.rglob("*"):
            if path.is_symlink():
                raise AuditError("unexpected link in the Steam folder")
            if path.is_file() and path.name != ".DS_Store" and path.stat().st_size:
                hashes.add(sha(path))
    return names, hashes


def pinned_exceptions(root):
    # Only pre-inspected, byte-identical third-party artifacts may contain
    # upstream CI paths and fixtures. Account and token checks still apply.
    lines = (root / "release/upstream-paths.sha256").read_text().splitlines()
    result = {}
    for line in lines:
        dg, name = line.split("  ", 1)
        if (not re.fullmatch("[a-f0-9]{64}", dg) or name in result
                or not name.startswith("Contents/Resources/")):
            raise AuditError("invalid upstream file identity")
        checked_name(name)
        result[name] = dg
    return result

class Audit:
    def __init__(self, markers, modules=(), game_hashes=(), exceptions=None):
        self.markers = private_markers(markers)
        self.modules = set(modules)
        self.game_hashes = set(game_hashes)
        self.exceptions = exceptions or {}
        self.repo_link = None
        self.counts = collections.Counter()
        self.bytes = 0

    @classmethod
    def for_publication(cls, root=ROOT, steam=None, extra=()):
        names, hashes = game_material(root, steam)
        license_bytes = (root / "LICENSE").read_bytes()
        if hashlib.sha256(license_bytes).hexdigest() != PUBLIC_LICENSE:
            raise AuditError("unreviewed project license")
        # Also apply the same restriction on a different build machine.
        credit = license_bytes.splitlines()[2].decode("utf-8").split()[3]
        audit = cls(identities(root).union(extra, {credit}), names, hashes, pinned_exceptions(root))
        audit.repo_link = re.compile(rb'(?:(?<=\()|(?<=href="))https://github\.com/'
                                     + re.escape(credit.encode()) + rb'/fable-tlc-recompiled-mac(?=[/)"#])')
        return audit

    def fail(self, reason):
        raise AuditError(f"{reason} (item {self.counts['entries']})")

    def name(self, name):
        self.counts["entries"] += 1
        if self.counts["entries"] > MAX_COUNT:
            self.fail("too many entries")
        key = checked_name(name)
        parts = key.split("/")
        if (any(p in BLOCKED_PARTS or p.startswith(("._", ".env.", "fable-graphics-v")) or p.endswith(".dsym")
                for p in parts) or parts[-1] in self.modules
                or PurePosixPath(key).suffix in BLOCKED_SUFFIXES or GAME_SOURCE.fullmatch(parts[-1])):
            self.fail("private or generated path")
        self.content(name.encode(), False)
        return key

    def content(self, raw, known):
        if raw.startswith(b"TLCHINT1"):
            self.fail("graphics cache from a local game profile")
        data = raw.lower()
        if any(m in data for m in self.markers):
            self.fail("local identity")
        for match in SECRET.finditer(raw):
            # A Rust symbol ending in "through_..." and a base64-encoded
            # embedded font both contain key prefixes inside a longer word.
            if (not match.start() or not raw[match.start()-1:match.start()].isalnum()
                    or match[0].startswith(b"-----")):
                self.fail("credential pattern")
        if not known:
            if PUBLIC_BREW in data:
                data = data.replace(PUBLIC_BREW, b"")
            if any(m in data for m in HOME_MARKERS):
                self.fail("unreviewed home or temporary path")
        if b"\x00" in raw and not known:
            # Compiled literals also occur in wide strings.
            for marker in HOME_MARKERS:
                if marker.decode().encode("utf-16le") in data or marker.decode().encode("utf-16be") in data:
                    self.fail("wide home or temporary path")

    def charge(self, n):
        if n < 0 or n > MAX_MEMBER or self.bytes + n > MAX_BYTES:
            self.fail("inspection limit")
        self.bytes += n

    def file(self, name, data, *, relative_app_path=None, depth=0, upstream=False):
        if depth > MAX_DEPTH:
            self.fail("archive nesting limit")
        self.charge(len(data))
        digest = hashlib.sha256(data).hexdigest()
        if digest in self.game_hashes:
            self.fail("Steam file hash")
        known = upstream or self.exceptions.get(relative_app_path) == digest
        if known and not upstream:
            self.counts["verified_upstream_inputs"] += 1
        if (depth == 0 and digest == PUBLIC_LICENSE and
                ((name == "LICENSE" and relative_app_path is None) or
                 relative_app_path == "Contents/Resources/LICENSE")):
            self.counts["reviewed_license_files"] += 1
            self.content(b"\n".join(data.splitlines()[:2] + data.splitlines()[3:]), False)
        elif (depth == 0 and relative_app_path is None and self.repo_link is not None
              and name in ("README.md", "README.ru.md", "RELEASE_NOTES.md")):
            # Keep auditing the URL suffix and every byte outside the link prefix.
            scrubbed, count = self.repo_link.subn(b"https://github.com/project", data)
            self.counts["reviewed_repository_links"] += count
            self.content(scrubbed, known)
        else:
            self.content(data, known)
        self.counts["files"] += 1
        if depth:
            self.counts["nested_files"] += 1
        key = name.casefold()
        if key.endswith((".ogg", ".mov", ".wav", ".m4a", ".mp4", ".mp3", ".dll", ".exe",
                         ".pem", ".pfx", ".rar", ".7z", ".dmg")) and not known:
            self.fail("unreviewed media, executable or archive")
        if key.endswith((".zip", ".whl", ".jar")) or data.startswith(b"PK\x03\x04"):
            self.counts["inner_archives"] += 1
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                self.nested_zip(archive, depth, known)
        elif key.endswith((".tar", ".tar.xz", ".tar.gz", ".tgz", ".tar.bz2", ".txz")):
            self.counts["inner_archives"] += 1
            seen = set()
            with tarfile.open(fileobj=io.BytesIO(data), mode="r|*") as archive:
                for record in archive:
                    token = self.name(record.name)
                    if token in seen:
                        self.fail("duplicate tar entry")
                    seen.add(token)
                    if record.isdir():
                        continue
                    if not record.isfile() or not 0 <= record.size <= MAX_MEMBER:
                        self.fail("uninspectable tar member")
                    with archive.extractfile(record) as stream:
                        self.file(record.name, stream.read(record.size + 1), depth=depth+1, upstream=known)
        elif key.endswith(".gz") or data.startswith(b"\x1f\x8b"):
            self.counts["inner_archives"] += 1
            label = name[:-3] if key.endswith(".gz") else "payload"
            self.name(label)
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
                self.file(label, stream.read(MAX_MEMBER + 1), depth=depth+1, upstream=known)
        elif key.endswith((".xz", ".bz2", ".zst")) or data.startswith((b"\xfd7zXZ\x00", b"BZh", b"7z\xbc\xaf\x27\x1c")):
            self.fail("unknown archive")

    def nested_zip(self, archive, depth, known):
        seen = set()
        for item in archive.infolist():
            token = self.name(item.filename)
            if token in seen:
                self.fail("duplicate zip entry")
            seen.add(token)
            if item.is_dir():
                continue
            if (item.file_size > MAX_MEMBER or item.flag_bits & 1
                    or stat.S_ISLNK(item.external_attr >> 16)):
                self.fail("uninspectable zip member")
            self.file(item.filename, archive.read(item), depth=depth+1, upstream=known)

    def report(self):
        return {"result": "pass", **dict(sorted(self.counts.items())),
                "bytes_including_unpacked_inputs": self.bytes}
