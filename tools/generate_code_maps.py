#!/usr/bin/env python3
"""Regenerate the address-only ahead-of-time translation maps on macOS."""
import argparse
from bisect import bisect_right
from collections import defaultdict, deque
import csv
import ctypes
import hashlib
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
# BuffJesus/FableDecomp, rebuild/manifest/functions.tsv at the revision below.
REVISION = "3a03a83e406951c6c3d87b0ba03946b02676ad71"
CATALOG_SHA256 = "6cd5e635cb55a87c6be99fa189e013820ec2a5de0ce74ccbe8ef9e322c1aeb29"


class Image:
    def __init__(self, path, digest, base=None):
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Unsupported image: {path}")
        pe = struct.unpack_from("<I", data, 0x3c)[0]
        nsec, = struct.unpack_from("<H", data, pe + 6)
        opt = pe + 24
        optsize, = struct.unpack_from("<H", data, pe + 20)
        preferred, = struct.unpack_from("<I", data, opt + 28)
        self.base = preferred if base is None else base
        entry, = struct.unpack_from("<I", data, opt + 16)
        size, = struct.unpack_from("<I", data, opt + 56)
        self.entry = self.base + entry
        self.image = bytearray(size)
        self.code = []
        for n in range(nsec):
            section = opt + optsize + n * 40
            vsize, rva, rsize, offset = struct.unpack_from("<4I", data, section + 8)
            flags, = struct.unpack_from("<I", data, section + 36)
            self.image[rva:rva + rsize] = data[offset:offset + rsize]
            if flags & 0x20000000:
                self.code.append((self.base + rva, self.base + rva + min(rsize, vsize)))
        self.relocated_code = set()
        reloc, length = struct.unpack_from("<II", data, opt + 96 + 5 * 8)
        delta = self.base - preferred
        if delta and not length:
            raise ValueError(f"{path.name} has no PE32 relocation directory")
        end = reloc + length
        while reloc < end:
            page, block = struct.unpack_from("<II", self.image, reloc)
            if block < 8 or block % 2 or reloc + block > end:
                raise ValueError(f"{path.name}: invalid relocation block")
            for entry_pos in range(reloc + 8, reloc + block, 2):
                item, = struct.unpack_from("<H", self.image, entry_pos)
                kind = item >> 12
                if kind == 0:
                    continue
                if kind != 3:
                    raise ValueError(f"{path.name}: unsupported relocation {kind}")
                place = page + (item & 0xfff)
                original, = struct.unpack_from("<I", self.image, place)
                target = (original + delta) & 0xffffffff
                struct.pack_into("<I", self.image, place, target)
                if self.code_end(target):
                    self.relocated_code.add((place, target))
            reloc += block
        self.exports = {self.entry}
        self.named_exports = {}
        export, = struct.unpack_from("<I", data, opt + 96)
        if export:
            num, names, funcs, strings, ordinals = struct.unpack_from("<5I", self.image, export + 20)
            for n in range(num):
                rva, = struct.unpack_from("<I", self.image, funcs + 4 * n)
                addr = self.base + rva
                if self.code_end(addr):
                    self.exports.add(addr)
            for n in range(names):
                name, = struct.unpack_from("<I", self.image, strings + 4 * n)
                ordinal, = struct.unpack_from("<H", self.image, ordinals + 2 * n)
                address, = struct.unpack_from("<I", self.image, funcs + 4 * ordinal)
                label = self.image[name:self.image.index(0, name)].decode("ascii")
                self.named_exports[label] = self.base + address

    def code_end(self, address):
        for start, end in self.code:
            if start <= address < end:
                return end
        return 0


def crt_math_paths(image):
    """Keep the original FP dispatchers callable on the runtime's non-SSE2 CPU."""
    starts = set()
    decoder = Disassembler()
    source = ctypes.addressof(ctypes.c_uint8.from_buffer(image.image))
    for name in ("atan", "exp", "log", "log10", "pow", "ceil", "floor", "modf"):
        entry = image.named_exports[name]
        pc = entry
        length, asm = decoder.instruction(source + pc - image.base, pc, 15)
        # All eight CRT exports have the same test of the CRT's SSE2 availability word.
        expected_flag = 0x7c38b300
        operand = re.fullmatch(rb"\$0,\s*(0x[0-9a-f]+|[0-9]+)", asm[1]) if len(asm) == 2 else None
        if not operand or asm[0] != b"cmpl" or int(operand[1], 0) != expected_flag:
            raise ValueError(f"{name}: expected SSE2 test at {pc:08x}")
        pc += length
        length, asm = decoder.instruction(source + pc - image.base, pc, 15)
        if len(asm) != 2 or asm[0] != b"je":
            raise ValueError(f"{name}: expected x87 conditional branch at {pc:08x}")
        sse2 = pc + length
        x87 = sse2 + int(asm[1])
        if not (image.code_end(sse2) and image.code_end(x87)):
            raise ValueError(f"{name}: math dispatch leaves the CRT")
        # Splitting both arms prevents an unsupported instruction in the optional SSE2
        # implementation from poisoning the common entry or the supported retail x87 body.
        starts.update((sse2, x87))
    return starts


def callback_seeds(image):
    # PE32 image-relative pointer evidence. Push-immediates seed callback arguments;
    # aligned non-code locations include vtables and initializer arrays.
    return {target for offset, target in image.relocated_code
            if (not image.code_end(image.base + offset) and offset % 4 == 0)
            or (offset and image.image[offset - 1] == 0x68)}


def referenced_gap_entries(image, output, catalog):
    """Find address-taken functions in a fixed-base executable without relocations."""
    data = image.image
    covered = bytearray(len(data))
    addresses = set()
    with (output / "spans.tsv").open() as source:
        for span in csv.DictReader(source, delimiter="\t"):
            pc = int(span["start"], 16) - image.base
            length = int(span["bytes"])
            covered[pc:pc + length] = b"\1" * length
            for digit in span["lengths"]:
                end = pc + int(digit, 16)
                # push imm32, mov r32,imm32, mov r/m32,imm32. Decode at
                # known instruction boundaries to exclude immediates in data.
                opcode = data[pc]
                if end - pc >= 5 and (opcode in (0x68, 0xc7) or 0xb8 <= opcode <= 0xbf):
                    target, = struct.unpack_from("<I", data, end - 4)
                    if target in catalog:
                        addresses.add(target)
                pc = end
    # Aligned data pointers include MSVC vtables and initializers. Confirm
    # each against the reference catalog, then let Ghidra claim its body.
    cursor = 0
    for first, last in sorted(image.code) + [(image.base + len(data), image.base + len(data))]:
        begin = (cursor + 3) & ~3
        end = (first - image.base) & ~3
        if begin < end:
            words = struct.iter_unpack("<I", memoryview(data)[begin:end])
            addresses.update(word for (word,) in words if word in catalog)
        cursor = last - image.base
    return {entry for entry in addresses if not covered[entry - image.base]}


def preserve_fallthrough_jumps(image, output):
    """Expose targets of explicit x86 jumps to the following instruction.

    The translator can emit a dispatcher jump for E9 0 / EB 0 even inside
    one Ghidra body. Its destination must be a named interior block.
    """
    target_file = output / "entries.tsv"
    rows = target_file.read_text().splitlines()
    entries = {row.split("\t", 1)[0]: row for row in rows[1:]}
    with (output / "spans.tsv").open() as source:
        for span in csv.DictReader(source, delimiter="\t"):
            owner = span["function"] or span["start"]
            pc = int(span["start"], 16) - image.base
            end = pc + int(span["bytes"])
            for digit in span["lengths"]:
                after = pc + int(digit, 16)
                # The destination must be a decoded instruction in this span.
                if after < end and image.image[pc] in (0xe9, 0xeb):
                    raw = image.image[pc:after]
                    if raw in (b"\xe9\0\0\0\0", b"\xeb\0"):
                        target = f"{image.base + after:08x}"
                        entries.setdefault(target, f"{target}\t{owner}\tbranch")
                pc = after
    target_file.write_text("\n".join([rows[0], *(entries[a] for a in sorted(entries))]) + "\n")


def export_ghidra(install, path, output, digest, candidate_functions=None, catalog=None):
    # Ghidra resolves tail-called static initializers, discontiguous code and switches.
    # For the main image, seed additional FableDecomp entries after the initial analysis.
    props = (install / "Ghidra/application.properties").read_text().splitlines()
    if "application.version=12.1.3" not in props:
        raise ValueError("Ghidra 12.1.3 is required to reproduce the checked-in map")
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unsupported image: {path}")
    with tempfile.TemporaryDirectory() as work:
        headless = [install / "support/analyzeHeadless", work, "map", "-max-cpu", "1"]
        scripts = ["-scriptPath", ROOT / "tools/ghidra"]
        analyze = ["-import", path.resolve()]
        if candidate_functions is not None:
            subprocess.run(headless + analyze, check=True)
            addresses = Path(work) / "function_addresses.txt"
            addresses.write_text("".join(f"{a:08x}\n" for a in sorted(candidate_functions)))
            analyze = ["-process", path.name, "-preScript", "SeedFableFunctions.java", addresses]
        export = ["-postScript", "ExportFableMap.java", output.resolve()]
        subprocess.run(headless + scripts + analyze + export, check=True)
        if catalog:
            entries = referenced_gap_entries(Image(path, digest), output, catalog)
            addresses = Path(work) / "address_taken.txt"
            addresses.write_text("".join(f"{entry:08x}\n" for entry in sorted(entries)))
            if entries:
                subprocess.run(headless + scripts + ["-process", path.name, "-preScript",
                               "SeedFableFunctions.java", addresses] + export, check=True)
            preserve_fallthrough_jumps(Image(path, digest), output)


class Disassembler:
    def __init__(self):
        cc = Path(subprocess.check_output(["xcrun", "--find", "clang"], text=True).strip())
        self.llvm = ctypes.CDLL(str(cc.parents[1] / "lib/libLTO.dylib"))
        self.llvm.lto_initialize_disassembler()
        create = self.llvm.LLVMCreateDisasm
        create.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_int,
                           ctypes.c_void_p, ctypes.c_void_p]
        create.restype = ctypes.c_void_p
        self.ctx = create(b"i386-pc-windows", None, 0, None, None)
        if not self.ctx:
            raise RuntimeError("LLVM x86 disassembler unavailable")
        self.decode = self.llvm.LLVMDisasmInstruction
        self.decode.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint64,
                                ctypes.c_uint64, ctypes.c_char_p, ctypes.c_size_t]
        self.decode.restype = ctypes.c_size_t
        self.out = ctypes.create_string_buffer(256)

    def instruction(self, ptr, pc, remaining):
        length = self.decode(self.ctx, ptr, min(15, remaining), pc, self.out, len(self.out))
        return length, self.out.value.split(None, 1)


def trace(image, seeds):
    decoder = Disassembler()
    data = image.image
    base = image.base
    data_ptr = ctypes.addressof(ctypes.c_uint8.from_buffer(data))
    # A nonzero byte is either a valid instruction length or 0xff (its interior).
    marks = bytearray(len(data))
    roots = {addr for addr in seeds if image.code_end(addr)} | image.exports
    pending = deque(sorted(roots))
    bodies = defaultdict(list)
    branches = set()
    switches = {}
    counts = defaultdict(int)
    while pending:
        owner = pending.popleft()
        if marks[owner - base]:
            continue
        blocks = [owner]
        while blocks:
            start = pc = blocks.pop()
            end = image.code_end(pc)
            lengths = bytearray()
            # Recognize the bounded MSVC "cmp $max,index; ja default; jmp *table(,index,4)".
            bound = None
            previous_cmp = None
            while pc < end:
                pos = pc - base
                if marks[pos] or (pc in roots and pc != owner):
                    if pc != owner:
                        branches.add((owner, pc))
                    break
                length, asm = decoder.instruction(data_ptr + pos, pc, end - pc)
                if not length or not asm or any(marks[pos:pos + length]):
                    counts["undecodable_or_overlapping_paths"] += 1
                    break
                if any(pc + n in roots for n in range(1, length)):
                    counts["conflicting_function_starts"] += 1
                    break
                marks[pos:pos + length] = bytes([length]) + b"\xff" * (length - 1)
                lengths.append(length)
                op = asm[0]
                arg = asm[1] if len(asm) > 1 else b""
                following = pc + length
                is_call = op in (b"calll", b"callw", b"call")
                jump = op in (b"jmpl", b"jmpw", b"jmp")
                transfer = is_call or op.startswith((b"j", b"loop"))
                if transfer and re.fullmatch(rb"-?(?:0x[0-9a-f]+|[0-9]+)", arg):
                    target = (following + int(arg, 0)) & 0xffffffff
                    if image.code_end(target):
                        if is_call and target not in roots:
                            roots.add(target)
                            pending.append(target)
                        elif not is_call:
                            branches.add((owner, target))
                            if target not in roots and not marks[target - base]:
                                blocks.append(target)
                    if jump:
                        break
                elif jump:
                    match = re.fullmatch(rb"\*([0-9]+)\(,(%e[a-z]+),4\)", arg)
                    if bound and match and bound[0] == match[2]:
                        table = int(match[1]) - base
                        size = bound[1]
                        if 0 < size <= 4096 and 0 <= table <= len(data) - size * 4:
                            targets = struct.unpack_from(f"<{size}I", data, table)
                            if all(image.code_end(t) for t in targets):
                                switches[owner, pc] = targets
                                blocks.extend(t for t in targets if t not in roots)
                    break
                if op.startswith((b"ret", b"iret")) or op in (b"int3", b"ud2", b"hlt"):
                    break
                # Preserve a bound only across the conditional guard and direct switch.
                bound = None
                if op in (b"ja", b"jae") and previous_cmp:
                    register, limit = previous_cmp
                    bound = (register, limit + int(op == b"ja"))
                previous_cmp = None
                if op == b"cmpl":
                    cmp_match = re.fullmatch(rb"\$([0-9]+),\s*(%e[a-z]+)", arg)
                    if cmp_match:
                        previous_cmp = (cmp_match[2], int(cmp_match[1]))
                pc = following
            if lengths:
                bodies[owner].append((start, lengths))
    ranges = []
    for owner, blocks in bodies.items():
        merged = []
        for start, lengths in sorted(blocks):
            if merged and merged[-1][0] + merged[-1][2] == start:
                merged[-1][1].extend(lengths)
                merged[-1][2] += sum(lengths)
            else:
                merged.append([start, lengths, sum(lengths)])
        bodies[owner] = merged
        ranges.extend((start, start + size, owner) for start, _, size in merged)
    ranges.sort()
    starts = [row[0] for row in ranges]
    entries = {}
    def locate(target):
        index = bisect_right(starts, target) - 1
        if index >= 0 and target < ranges[index][1] and marks[target - base] != 255:
            return ranges[index][2]
        return None
    for source, target in sorted(branches):
        owner = locate(target)
        if owner is not None and owner != source and owner != target:
            entries[target] = owner, "branch"
    for site, targets in list(switches.items()):
        if any(locate(t) is None for t in targets):
            del switches[site]
            continue
        for t in targets:
            owner = locate(t)
            if t != owner:
                entries[t] = owner, "table"
    # A direct CALL may have been discovered after another function already
    # claimed its target (common in VC7.1 shared exception-cleanup tails).
    return bodies, entries, switches, counts, roots


def write_map(out, name, digest, image, seeds, fix_shared_calls=False):
    bodies, entries, switches, counts, roots = trace(image, seeds)
    if fix_shared_calls:
        while roots - seeds:
            seeds.update(roots)
            bodies, entries, switches, counts, roots = trace(image, seeds)
    out.mkdir(parents=True, exist_ok=True)
    instructions = total = 0
    with (out / "spans.tsv").open("w") as spans:
        spans.write("function\tstart\tbytes\tlengths\n")
        for owner, blocks in sorted(bodies.items()):
            for start, lengths, size in blocks:
                instructions += len(lengths)
                total += size
                digits = "".join(format(n, "x") for n in lengths)
                func = "" if owner == start else f"{owner:08x}"
                spans.write(f"{func}\t{start:08x}\t{size}\t{digits}\n")
    with (out / "entries.tsv").open("w") as dest:
        dest.write("address\towner\tkind\n")
        for addr, (owner, kind) in sorted(entries.items()):
            dest.write(f"{addr:08x}\t{owner:08x}\t{kind}\n")
    with (out / "tables.tsv").open("w") as dest:
        dest.write("function\tsite\ttargets\n")
        for (owner, site), targets in sorted(switches.items()):
            values = ",".join(f"{t:08x}" for t in targets)
            dest.write(f"{owner:08x}\t{site:08x}\t{values}\n")
    (out / "noreturn.tsv").write_text("address\tkind\n")
    (out / "metadata.txt").write_text(
        f"format=recomp-code-map-v3\nstatus=complete\nprogram={name}\n"
        f"executable_sha256={digest}\nlanguage=x86:LE:32:default\n"
        f"image_base={image.base:08x}\nfunctions={len(bodies)}\n"
        f"instructions={instructions}\ninstruction_bytes={total}\nprovenance=provisional-sweep\n"
    )
    print(f"{name}: {len(bodies)} functions, {instructions} instructions, "
          f"{len(switches)} bounded switches; {dict(counts)}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, default=ROOT / "Fable The Lost Chapters")
    parser.add_argument("--catalog", type=Path, required=True, help=f"functions.tsv at {REVISION}")
    parser.add_argument("--output", type=Path, default=ROOT)
    parser.add_argument("--ghidra", type=Path, default=os.environ.get("GHIDRA_INSTALL_DIR"),
                        help="Ghidra 12.1.3 installation with a native decompiler (or GHIDRA_INSTALL_DIR)")
    args = parser.parse_args()
    if not args.ghidra or not (args.ghidra / "support/analyzeHeadless").is_file():
        parser.error("--ghidra must point to a Ghidra 12.1.3 installation")
    if hashlib.sha256(args.catalog.read_bytes()).hexdigest() != CATALOG_SHA256:
        parser.error(f"expected unmodified FableDecomp functions.tsv at {REVISION}")
    config = tomllib.loads((ROOT / "game.toml").read_text())
    for module, spec in sorted(config["modules"]["aux"].items()):
        path = args.install / spec["name"]
        if module == "msvcp71":
            export_ghidra(args.ghidra, path, args.output / f"metadata-{module}", spec["sha256"])
            continue
        image = Image(path, spec["sha256"], spec["base"])
        seeds = callback_seeds(image)
        if module == "msvcr71":
            seeds.update(crt_math_paths(image))
            # Use Ghidra's function ownership as extra seeds; retain the
            # hash-specific CPU-dispatch and PE relocation callback boundaries.
            with tempfile.TemporaryDirectory() as work:
                listing = Path(work) / "map"
                export_ghidra(args.ghidra, path, listing, spec["sha256"])
                with (listing / "spans.tsv").open() as spans:
                    seeds.update(int(r["function"] or r["start"], 16)
                                 for r in csv.DictReader(spans, delimiter="\t"))
        write_map(args.output / f"metadata-{module}", path.name, spec["sha256"], image, seeds,
                  fix_shared_calls=True)
    game = config["game"]
    image = Image(args.install / game["executable"], game["sha256"])
    with args.catalog.open() as source:
        candidates = {int(r["address"], 16): r["clean_decompile"]
                      for r in csv.DictReader(source, delimiter="\t")
                      if image.code_end(int(r["address"], 16))}
        seeds = {address for address, grade in candidates.items() if grade in ("yes", "unmeasured")}
    export_ghidra(args.ghidra, args.install / game["executable"], args.output / "metadata",
                  game["sha256"], seeds, candidates)


if __name__ == "__main__":
    main()
