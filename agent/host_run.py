#!/usr/bin/env python3
"""host_run.py — one QEMU guest session for the IPC Lens agent stage.

Boots the QNX 8.0 guest with the proven bench machinery
(bench/host_capture.py: boot + serial sshd restart + key ssh), then:

  1. runs agent/ability_neg          -> NEGTEST lines (design §8.3)
  2. runs agent/guest_run_ipcctl.sh  -> /tmp/ipcctl.kev with IPCLENS
     user-event markers + agent status transcript (design §8.2)
  3. inventories the guest's secpol tooling (secpolpush & friends) so
     the §8.3 policy attempt is based on what the image really has.

Artifacts land in agent/logs/ and traces/agent/ipcctl.kev. The QEMU
process is left running (pidfile: sdp/work/qnx-target/output/qemu.pid)
so follow-up ssh steps (e.g. a secpol push) can reuse the session;
kill it via that pidfile when done.

Usage:  python3 agent/host_run.py
"""

import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BENCH = os.path.join(HERE, "..", "bench")
sys.path.insert(0, BENCH)

import host_capture as hc  # noqa: E402  (boot/ssh machinery, main-guarded)

LOGS = os.path.join(HERE, "logs")
TRACES = os.path.join(HERE, "..", "traces", "agent")


def ssh(cmd, timeout=60):
    r = hc.sh(hc.SSH + [cmd], timeout=timeout)
    return r


def main():
    os.makedirs(LOGS, exist_ok=True)
    os.makedirs(TRACES, exist_ok=True)

    if not hc.ssh_ok():
        print("booting QEMU guest...", flush=True)
        hc.boot_qemu()
        ser = hc.Serial()
        if not ser.wait_for(b"Startup complete", timeout=180):
            raise RuntimeError("guest boot banner never completed")
        print("guest booted; starting sshd over serial...", flush=True)
        ser.cmd("OPENSSL_ia32cap=0 /system/bin/sshd "
                "-f /system/etc/ssh/sshd_config", timeout=30)
        for _ in range(30):
            if hc.ssh_ok():
                break
            time.sleep(2)
        else:
            raise RuntimeError("ssh never came up")
    print("ssh OK", flush=True)

    files = [os.path.join(HERE, "bin", "ipcctl"),
             os.path.join(HERE, "bin", "ability_neg"),
             os.path.join(HERE, "guest_run_ipcctl.sh")]
    r = hc.sh(hc.SCP + files + ["root@localhost:/tmp/"], timeout=120)
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        raise RuntimeError("scp push failed")
    ssh("chmod +x /tmp/ipcctl /tmp/ability_neg /tmp/guest_run_ipcctl.sh",
        timeout=30)

    print("=== ability_neg ===", flush=True)
    r = ssh("/tmp/ability_neg", timeout=60)
    neg = r.stdout + r.stderr
    print(neg)
    with open(os.path.join(LOGS, "ability_neg.log"), "w") as fh:
        fh.write(neg)

    print("=== guest_run_ipcctl ===", flush=True)
    r = ssh("/tmp/guest_run_ipcctl.sh", timeout=120)
    out = r.stdout + r.stderr
    print(out[-3000:])
    with open(os.path.join(LOGS, "ipcctl-run.log"), "w") as fh:
        fh.write(out)
    if "GUEST_RUN_IPCCTL_DONE" not in out:
        raise RuntimeError("guest_run_ipcctl did not complete")

    r = hc.sh(hc.SCP + ["root@localhost:/tmp/ipcctl.kev",
                        os.path.join(TRACES, "ipcctl.kev")], timeout=120)
    if r.returncode != 0:
        raise RuntimeError("scp fetch ipcctl.kev failed")
    size = os.path.getsize(os.path.join(TRACES, "ipcctl.kev"))
    print(f"=== ipcctl.kev captured: {size} bytes", flush=True)

    print("=== secpol tool inventory ===", flush=True)
    r = ssh("ls /usr/sbin /sbin /system/bin 2>/dev/null | grep -i secpol; "
            "which secpolpush secpollaunch secpolgenerate secpolmonitor "
            "secpol 2>/dev/null; echo INVENTORY_DONE", timeout=30)
    print(r.stdout)
    with open(os.path.join(LOGS, "secpol-inventory.log"), "w") as fh:
        fh.write(r.stdout + r.stderr)

    print("AGENT HOST RUN DONE (QEMU left running)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
