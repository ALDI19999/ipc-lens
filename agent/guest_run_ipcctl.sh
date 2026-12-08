#!/bin/sh
# guest_run_ipcctl.sh — runs INSIDE the QNX guest (via ssh).
#
#   guest_run_ipcctl.sh
#
# Starts the /dev/ipcctl agent, starts tracelogger, stamps a scenario
# through the device (BEGIN / CHID / MARK / END), reads the agent's
# status back, stops the trace, and leaves:
#   /tmp/ipcctl.kev   capture carrying the IPCLENS user-event markers
#   /tmp/ipcctl.log   this script's transcript (incl. agent status)
set -e
rm -f /dev/shmem/tracebuffer.kev /tmp/ipcctl.kev

/tmp/ipcctl > /tmp/ipcctl-agent.log 2>&1 &
AGENT=$!
sleep 1
ls -l /dev/ipcctl
cat /tmp/ipcctl-agent.log

tracelogger -w -s 8 &
TL=$!
sleep 1
echo "BEGIN ipcctl-demo" > /dev/ipcctl
echo "CHID 5 bench_server" > /dev/ipcctl
echo "MARK midpoint" > /dev/ipcctl
sleep 2
echo "END ipcctl-demo" > /dev/ipcctl
echo "--- agent status ---"
cat /dev/ipcctl
wait $TL
sleep 1
cp /dev/shmem/tracebuffer.kev /tmp/ipcctl.kev
ls -l /tmp/ipcctl.kev
kill $AGENT 2>/dev/null || true
echo "GUEST_RUN_IPCCTL_DONE"
