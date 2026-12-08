#!/bin/bash
# Cross-compile every bench scenario for the QNX 8.0 x86_64 guest.
# Requires the SDP environment (~/qnx800). Output: bench/bin/.
# (bash, not sh: qnxsdp-env.sh uses bash syntax.)
set -e
cd "$(dirname "$0")"
if [ -z "$QNX_HOST" ]; then
    # shellcheck disable=SC1091
    . "$HOME/qnx800/qnxsdp-env.sh" >/dev/null
fi
mkdir -p bin
for src in src/bench_*.c; do
    out="bin/$(basename "$src" .c)"
    echo "qcc -> $out"
    qcc -Vgcc_ntox86_64 -Wall -Wextra -O2 -o "$out" "$src"
done
echo "bench build OK: $(ls bin | tr '\n' ' ')"
