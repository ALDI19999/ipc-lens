#!/bin/bash
# Cross-compile the IPC Lens target agent + ability negative test for
# the QNX 8.0 x86_64 guest. Requires the SDP environment (~/qnx800).
# Output: agent/bin/. (bash, not sh: qnxsdp-env.sh uses bash syntax.)
set -e
cd "$(dirname "$0")"
if [ -z "$QNX_HOST" ]; then
    # shellcheck disable=SC1091
    . "$HOME/qnx800/qnxsdp-env.sh" >/dev/null
fi
mkdir -p bin
for src in ipcctl.c ability_neg.c ipcctl_client.c; do
    out="bin/$(basename "$src" .c)"
    echo "qcc -> $out"
    qcc -Vgcc_ntox86_64 -Wall -Wextra -O2 -o "$out" "$src"
done
echo "agent build OK: $(ls bin | tr '\n' ' ')"
