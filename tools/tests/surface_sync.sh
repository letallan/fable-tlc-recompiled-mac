#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
root=${1:-build/fast-rc}
graphics="$root/toolkit/kit/graphics"
dir=$(mktemp -d "$root/surface-test.XXXXXXXX")
export CARGO_HOME="$PWD/build/rust/cargo" RUSTUP_HOME="$PWD/build/rust/rustup"
export RUSTUP_TOOLCHAIN=1.99.1
export FABLE_SURFACE_TEST="$(cd "$dir" && pwd)/module.rs"
python3 - "$graphics" "$FABLE_SURFACE_TEST" <<'PY'
from pathlib import Path
import json
import re
import sys

root = Path(sys.argv[1]).resolve()
src = root / "gpu/src/surface_sync.rs"
Path(sys.argv[2]).write_text(f"#[path={json.dumps(str(src), ensure_ascii=False)}] mod surface_sync;\n")
all_sources = [p for crate in ("gpu", "compositor", "d3d8-wgpu")
               for p in (root / crate / "src").rglob("*.rs") if p != src]
submission_sites = configure_sites = 0
for p in all_sources:
    data = p.read_text()
    if re.search(r"\b(?:queue(?:\(\))?\s*\.\s*submit|surface\s*\.\s*configure)\(", data):
        raise SystemExit(f"Unprotected queue or surface in {p}")
    submission_sites += data.count("recomp_gpu::surface_sync::submit(")
    configure_sites += data.count("recomp_gpu::surface_sync::configure(")
if (submission_sites, configure_sites) != (18, 4):
    raise SystemExit(f"Unexpected protected call counts {submission_sites}, {configure_sites}")
print(f"Verified {submission_sites} submission sites and {configure_sites} configuration sites")
PY
"$CARGO_HOME/bin/rustc" --edition=2024 -Dwarnings --test -O tools/tests/surface_sync.rs -o "$dir/test"
python3 - "$dir/test" <<'PY'
import subprocess
import sys
subprocess.run([sys.argv[1], "--test-threads", "1"], timeout=20, check=True)
PY
