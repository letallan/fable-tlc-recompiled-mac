"""Accelerate the Fable format enumeration using the local Steam executable."""
import hashlib
from pathlib import Path
import struct

EXE = "41dc91090ae853715ac06d2e9fc96e5d545381d197ed55d624c642f34509ac10"
TABLE = 0x0129BA40
STRIDE = 36
COUNT = 46
MULTIPLIER = 0xDE049695
INITIALIZE = b"""v1056 = (uint32_t)(0x129ba48u);
v1062 = (uint32_t)(0x0u);
goto B1;
}
B1:;
// 009e3840  CMP dword ptr [EAX + -0x8],ESI
v194 = (uint32_t)(v1056 + 0xfffffff8u);
v201 = (uint32_t)(recomp_rd32_(arena_, (uint32_t)(v194)));
v231 = (uint32_t)(v201 - v78);
"""


def formats(executable):
    """No original table or translated bodies are shipped with the profile."""
    image = Path(executable).read_bytes()
    if hashlib.sha256(image).hexdigest() != EXE:
        raise ValueError("Format hints require the pinned Fable.exe")
    pe, = struct.unpack_from("<I", image, 60)
    num, = struct.unpack_from("<H", image, pe+6)
    size, = struct.unpack_from("<H", image, pe+20)
    base, = struct.unpack_from("<I", image, pe+52)
    for i in range(num):
        section = pe + 24 + size + 40*i
        rva, raw_size, offset = struct.unpack_from("<III", image, section+12)
        flags, = struct.unpack_from("<I", image, section+36)
        start = TABLE - base - rva
        if not (0 <= start and start + (COUNT+1)*STRIDE <= raw_size):
            continue
        if image[section:section+8].rstrip(b"\0") != b".rdata" or flags != 0x40000040:
            raise ValueError("Format table is not read-only initialized data")
        entries = [struct.unpack_from("<I4xI", image, offset+start+k*STRIDE) for k in range(COUNT+1)]
        if [i for i, (_, bits) in enumerate(entries) if bits == 0xffffffff] != [COUNT]:
            raise ValueError("Unexpected format table length")
        return [v for v, _ in entries[:-1]]
    raise ValueError("Missing format table")


def slot(value):
    return ((value * MULTIPLIER) & 0xFFFFFFFF) >> 25


def index_table(values):
    result = [0] * 128
    occupied = set()
    for i, key in enumerate(values):
        pos = slot(key)
        if pos in occupied:
            raise ValueError("Colliding format hints")
        result[pos] = i
        occupied.add(pos)
    if len(occupied) != COUNT:
        raise ValueError("Missing format hints")
    return result


def replacement(values):
    table = ",".join(map(str, index_table(values)))
    hint = f"""static const uint8_t fable_formats[128] = {{{table}}};
const uint32_t candidate = fable_formats[(v78 * 0x{MULTIPLIER:08x}u) >> 25];
v1062 = recomp_rd32_(arena_, 0x{TABLE:x}u + {STRIDE}u * candidate) == v78 ? candidate : 0u;
v1056 = 0x{TABLE + 8:x}u + {STRIDE}u * v1062;
""".encode()
    return hint + INITIALIZE[INITIALIZE.index(b"goto B1;"):]


def specialize(chunk, values):
    # Only the initial search position changes. Keep the original loop,
    # flags, stack and exits of both direct and CPU-struct variants.
    names = [b"void " + prefix + b"_009e3830(" for prefix in (b"raw", b"direct")]
    if chunk.count(INITIALIZE) != 2 or any(chunk.count(n) != 1 for n in names):
        raise ValueError("Unexpected translated format lookup")
    for name in names:
        start = chunk.index(name)
        if chunk[start:start+2048].partition(b"\nvoid ")[0].count(INITIALIZE) != 1:
            raise ValueError("Unexpected format lookup prologue")
    return chunk.replace(INITIALIZE, replacement(values))


def apply(directory, exe):
    paths = [p for p in directory.glob("chunk_009e0000_*.c") if b"void raw_009e3830(" in p.read_bytes()]
    if len(paths) != 1:
        raise ValueError("Expected one format lookup compilation unit")
    source = paths[0]
    source.write_bytes(specialize(source.read_bytes(), formats(exe)))
