#!/bin/sh
# guest_run.sh — runs INSIDE the QNX guest (via ssh).
#
#   guest_run.sh <out-name> <trace-seconds> <binary> [args...]
#
# Starts tracelogger, gives it a head start so the capture window
# covers the scenario's own timeline offsets, runs the scenario,
# waits for the trace to finish, kills the scenario, and leaves:
#   /tmp/<out-name>.kev   the capture
#   /tmp/<out-name>.log   the scenario's stdout (ground-truth prints)
set -e
OUT=$1; SECS=$2; BIN=$3; shift 3
rm -f /dev/shmem/tracebuffer.kev
tracelogger -w -s "$SECS" &
TL=$!
sleep 1
"$BIN" "$@" > "/tmp/$OUT.log" 2>&1 &
SCEN=$!
wait $TL
kill $SCEN 2>/dev/null || true
sleep 1
cp /dev/shmem/tracebuffer.kev "/tmp/$OUT.kev"
ls -l "/tmp/$OUT.kev"
cat "/tmp/$OUT.log"
