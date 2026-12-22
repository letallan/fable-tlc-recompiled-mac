#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
root=${1:-build/fast-rc}
dir=$(mktemp -d "$root/entry-observers.XXXXXXXX")
/usr/bin/clang++ -O2 -Wall -Wextra -Werror -std=c++20 -Inative \
    -I"$root/recomp/gen" -I"$root/toolkit/kit/runtime" \
    native/qa_observers.cpp tools/tests/qa_observers.cpp -o "$dir/test"
"$dir/test"
echo "Verified original bodies and return values for six translated entries."
