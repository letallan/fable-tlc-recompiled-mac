#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
root=${1:-build/fast-rc}
dir=$(mktemp -d "$root/queue-test.XXXXXXXX")
/usr/bin/clang++ -O2 -Wall -Wextra -Werror -std=c++20 -I"$root/toolkit/kit/host/gpu" \
    tools/tests/trace_queue.cpp -o "$dir/test"
(cd "$dir" && FABLE_PACING_TRACE=present.csv FABLE_SPIKE_TRACE=spikes.bin \
    FABLE_PRODUCER_TRACE=producer.csv ./test 2>test.log)
grep -q 'expected overflow lost=1 io_error=0' "$dir/test.log"
grep -q 'expected I/O failure lost=0 io_error=1' "$dir/test.log"
(cd "$dir" && unset FABLE_SPIKE_TRACE && FABLE_CPU_SAMPLES=samples.bin ./test samples)
python3 - "$dir" <<'PY'
import csv, struct, sys
from pathlib import Path
out = Path(sys.argv[1])
with (out / 'present.csv').open() as stream:
    first, second = csv.DictReader(stream)
assert first['event'] == 'simulation' and first['tick'] == '16' and first['tick_hz'] == '15'
assert second['event'] == 'present' and second['gpu'] == 'GPU, "A"'
assert second['frame_id'] == '42' and second['repeat'] == '1'
assert second['render_h'] == '1200' and second['source'] == 'fable-tlc'
with (out / 'producer.csv').open() as stream:
    before, after = csv.DictReader(stream)
assert int(before['frame_id']) == (1 << 63) + 1 and int(after['frame_id']) == (1 << 63) + 2
assert int(after['draw_total']) - int(before['draw_total']) == 244
assert 0 < int(before['time_ns']) < int(after['time_ns'])
assert 0 <= int(before['cpu_ns']) <= int(after['cpu_ns'])
assert int(after['major_faults']) >= 0
assert (out / "spikes.bin").read_bytes() == b'FSPIKE01' + struct.pack('<8Q', 8, 9, 42, 150, 300, 5, 6, 7)
assert (out / "samples.bin").read_bytes() == b'FSPIKE01' + struct.pack('<8Q', 17, 9, 42, 150, 300, 5, 6, 7)
print('CSV and binary trace formats passed')
PY
