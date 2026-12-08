#!/bin/sh
# guest_run_secpol.sh — runs INSIDE the QNX guest (via ssh).
#
# Secpol ENFORCEMENT test (design §8.3, maximization stage):
# the guest was booted from an IFS that carries the compiled policy
# at /proc/boot/secpol.bin plus the secpolpush utility (the stock
# image had neither). This script:
#
#   phase 0  baseline: agent + client with NO policy pushed (control)
#   phase 1  secpolpush — push the compiled policy into procnto
#   phase 2  agent under restricted_t must FAIL to attach /dev/ipcctl
#            (restricted_t holds no PATHSPACE grant)
#   phase 3  agent under ipcctl_t attaches and serves
#   phase 4  client under bench_t (CHANNEL_CONNECT grant) succeeds
#   phase 5  client under restricted_t (no grant) is REFUSED at open
#   phase 6  BEGIN/MARK/END markers stamped under the enforced policy
#            are captured by tracelogger and read back by traceprinter
#
# Everything is echoed to stdout; the host driver saves the whole
# transcript as bench/logs/secpol-enforced.log.

echo "=== SECPOL ENFORCEMENT TEST (guest) ==="
echo "--- policy artifacts baked into the IFS ---"
ls -l /proc/boot/secpol.bin /proc/boot/secpolpush
secpol -i /proc/boot/secpol.bin -v > /tmp/secpol-validate.txt 2>&1
cat /tmp/secpol-validate.txt
secpol -i /proc/boot/secpol.bin -c dump > /tmp/secpol-blobdump.txt 2>&1
echo "blobdump rc=$? lines=$(wc -l < /tmp/secpol-blobdump.txt)"

echo "--- phase 0: baseline, NO policy pushed ---"
/tmp/ipcctl > /tmp/agent-base.log 2>&1 &
AGENT0=$!
sleep 1
cat /tmp/agent-base.log
/tmp/ipcctl_client baseline "MARK baseline-nopolicy"
echo "baseline client rc=$?"
kill $AGENT0 2>/dev/null
sleep 1

echo "--- phase 1: secpolpush ---"
secpolpush
echo "secpolpush rc=$?"

echo "--- phase 2: agent under restricted_t (attach must fail) ---"
on -T restricted_t /tmp/ipcctl > /tmp/agent-restricted.log 2>&1 &
RPID=$!
sleep 2
if kill -0 $RPID 2>/dev/null; then
    echo "agent-under-restricted_t: STILL RUNNING (attach NOT denied)"
    kill $RPID 2>/dev/null
    sleep 1
else
    wait $RPID
    echo "agent-under-restricted_t: exited rc=$?"
fi
cat /tmp/agent-restricted.log
if [ -e /dev/ipcctl ]; then
    echo "/dev/ipcctl EXISTS after restricted_t attempt (unexpected)"
    ls -l /dev/ipcctl
else
    echo "/dev/ipcctl absent (attach denied, as the policy requires)"
fi

echo "--- phase 3: agent under ipcctl_t ---"
on -T ipcctl_t /tmp/ipcctl > /tmp/agent-sec.log 2>&1 &
AGENT1=$!
sleep 1
cat /tmp/agent-sec.log
ls -l /dev/ipcctl
echo "--- shell (type default) read attempt: the default connect"
echo "    rule only covers default-type channels, so this must fail ---"
cat /dev/ipcctl
echo "shell cat rc=$?"

echo "--- phase 4: client under bench_t (grant) ---"
on -T bench_t /tmp/ipcctl_client allowed "MARK under-policy-bench"
echo "bench_t client rc=$?"

echo "--- phase 5: client under restricted_t (no grant) ---"
on -T restricted_t /tmp/ipcctl_client denied "MARK under-policy-restricted"
echo "restricted_t client rc=$?"

echo "--- phase 6: markers under enforced policy, traced ---"
rm -f /dev/shmem/tracebuffer.kev /tmp/secpol.kev
tracelogger -w -s 6 &
TL=$!
sleep 1
on -T bench_t /tmp/ipcctl_client m1 "BEGIN secpol-enforced"
on -T bench_t /tmp/ipcctl_client m2 "MARK policy-active"
on -T bench_t /tmp/ipcctl_client m3 "END secpol-enforced"
wait $TL
sleep 1
cp /dev/shmem/tracebuffer.kev /tmp/secpol.kev
ls -l /tmp/secpol.kev
echo "(markers in this capture are read back on the host with the"
echo " SDP traceprinter and the IPC Lens parser)"

echo "--- final agent status (via bench_t client) ---"
on -T bench_t /tmp/ipcctl_client final "MARK final-status"
kill $AGENT1 2>/dev/null
echo "SECPOL_TEST_DONE"
