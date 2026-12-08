#!/usr/bin/env python3
"""host_secpol.py — boot the secpol IFS and run the enforcement test.

Boots the QNX 8.0 QEMU guest from output/ifs-secpol.bin (the stock
image plus /proc/boot/secpol.bin and /proc/boot/secpolpush), using
the same proven recipe as bench/host_capture.py (serial sshd start,
key-based ssh). Pushes the agent, the policy test client and the
guest script; runs the script; fetches the transcript artifacts and
the marker capture; then shuts QEMU down via the monitor socket.

Outputs (into ipc-lens):
    bench/logs/secpol-enforced.log         full guest transcript
    bench/logs/secpol-enforced.markers.txt traceprinter USREVENT lines
    bench/logs/secpol-enforced.blobdump.txt compiled-blob type/PMR dump
    traces/bench/secpol-enforced.kev       marker capture under policy
"""

import os
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WORK = os.path.expanduser("~/workspace/qnx-global/sdp/work")
TARGET = os.path.join(WORK, "qnx-target")
SERIAL_SOCK = os.path.join(WORK, "serial.sock")
MON_SOCK = os.path.join(WORK, "monitor.sock")
KERNEL = "output/ifs-secpol.bin"
LOGS_OUT = os.path.join(ROOT, "bench", "logs")
TRACES_OUT = os.path.join(ROOT, "traces", "bench")

GUEST_KEY = os.path.join(WORK, "guest_key")
# ControlMaster: every host->guest transfer rides ONE ssh connection
# established BEFORE the policy push. Measured reason: after
# secpolpush, sshd can no longer set up fresh login sessions, so
# per-command connections would strand the artifacts in the guest.
MUX = ["-o", "ControlMaster=auto",
       "-o", "ControlPath=/tmp/ipclens-ssh-mux",
       "-o", "ControlPersist=300"]
SSH = ["ssh", "-p", "2222", "-o", "StrictHostKeyChecking=no",
       "-o", "UserKnownHostsFile=/dev/null", "-o", "ConnectTimeout=10",
       "-o", "IdentitiesOnly=yes", "-i", GUEST_KEY] + MUX + \
      ["root@localhost"]
SCP = ["scp", "-P", "2222", "-o", "StrictHostKeyChecking=no",
       "-o", "UserKnownHostsFile=/dev/null",
       "-o", "IdentitiesOnly=yes", "-i", GUEST_KEY] + MUX


def sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def ssh_ok():
    return sh(SSH + ["true"], timeout=20).returncode == 0


class Serial:
    def __init__(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(SERIAL_SOCK)
        self.sock.setblocking(False)
        self.buf = b""
        self.counter = 0

    def _pump(self, timeout):
        end = time.time() + timeout
        while time.time() < end:
            try:
                data = self.sock.recv(65536)
                if data:
                    self.buf += data
                    end = time.time() + 0.4
            except BlockingIOError:
                time.sleep(0.1)

    def wait_for(self, needle: bytes, timeout=120):
        end = time.time() + timeout
        while time.time() < end:
            if needle in self.buf:
                self.buf = self.buf.split(needle, 1)[1]
                return True
            self._pump(2)
        return needle in self.buf

    def cmd(self, command, timeout=60):
        self.counter += 1
        marker = f"__DONE_{self.counter}__".encode()
        self.sock.sendall(command.encode() + b"\n")
        self.sock.sendall(b"echo " + marker + b"\n")
        ok = self.wait_for(marker + b"\n", timeout) or \
            self.wait_for(marker, timeout)
        out = self.buf.decode("utf-8", "replace")
        self.buf = b""
        if not ok:
            raise RuntimeError(f"serial command timed out: {command}")
        return out


def boot_qemu():
    for p in (SERIAL_SOCK, MON_SOCK):
        if os.path.exists(p):
            os.unlink(p)
    cmd = [
        "qemu-system-x86_64",
        "-smp", "2", "-cpu", "max", "-m", "1G",
        "-drive", "file=output/disk-qemu.vmdk,if=ide,id=drv0",
        "-kernel", KERNEL,
        "-netdev", "user,id=net0,hostfwd=tcp::2222-:22",
        "-device", "virtio-net-pci,netdev=net0,"
                   "mac=52:54:00:6d:f2:94",
        "-object", "rng-random,filename=/dev/urandom,id=rng0",
        "-device", "virtio-rng-pci,rng=rng0",
        "-display", "none",
        "-serial", f"unix:{SERIAL_SOCK},server,nowait",
        "-monitor", f"unix:{MON_SOCK},server,nowait",
        "-pidfile", "output/qemu.pid",
    ]
    err = open(os.path.join(LOGS_OUT, "secpol-enforced.qemu-stderr.log"),
               "wb")
    proc = subprocess.Popen(cmd, cwd=TARGET, stdout=err, stderr=err)
    deadline = time.time() + 30
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"QEMU exited early rc={proc.returncode}")
        if os.path.exists(SERIAL_SOCK):
            return proc
        time.sleep(0.5)
    raise RuntimeError("serial socket never appeared")


def shutdown_qemu():
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.connect(MON_SOCK)
        s.settimeout(2)
        try:
            s.recv(4096)  # monitor banner must be drained first
        except OSError:
            pass
        s.sendall(b"quit\n")
        time.sleep(1)
        s.close()
    except OSError:
        pass
    time.sleep(2)


def main():
    os.makedirs(LOGS_OUT, exist_ok=True)
    os.makedirs(TRACES_OUT, exist_ok=True)
    if ssh_ok():
        print("guest already up — refusing to share a session; "
              "shut it down first", flush=True)
        return 2
    print(f"booting QEMU guest from {KERNEL}...", flush=True)
    proc = boot_qemu()
    try:
        ser = Serial()
        if not ser.wait_for(b"Startup complete", timeout=180):
            raise RuntimeError("guest boot banner never completed")
        print("guest booted; starting sshd over serial...", flush=True)
        ser.cmd("OPENSSL_ia32cap=0 /system/bin/sshd "
                "-f /system/etc/ssh/sshd_config", timeout=30)
        for _ in range(30):
            if ssh_ok():
                break
            time.sleep(2)
        else:
            raise RuntimeError("ssh never came up")
        print("ssh OK", flush=True)

        files = [os.path.join(HERE, "bin", "ipcctl"),
                 os.path.join(HERE, "bin", "ipcctl_client"),
                 os.path.join(HERE, "guest_run_secpol.sh")]
        r = sh(SCP + files + ["root@localhost:/tmp/"], timeout=120)
        if r.returncode != 0:
            print(r.stdout, r.stderr)
            raise RuntimeError("scp push failed")
        sh(SSH + ["chmod +x /tmp/ipcctl /tmp/ipcctl_client "
                  "/tmp/guest_run_secpol.sh"], timeout=30)

        print("=== running guest_run_secpol.sh ===", flush=True)
        r = sh(SSH + ["/tmp/guest_run_secpol.sh"], timeout=300)
        transcript = r.stdout + r.stderr
        with open(os.path.join(LOGS_OUT, "secpol-enforced.log"),
                  "w") as fh:
            fh.write(transcript)
        print(transcript[-6000:])
        if "SECPOL_TEST_DONE" not in transcript:
            raise RuntimeError("guest script did not run to completion")

        kev_local = os.path.join(TRACES_OUT, "secpol-enforced.kev")
        for remote, local in [
            ("/tmp/secpol.kev", kev_local),
            ("/tmp/secpol-blobdump.txt",
             os.path.join(LOGS_OUT, "secpol-enforced.blobdump.txt")),
        ]:
            r = sh(SCP + [f"root@localhost:{remote}", local], timeout=120)
            if r.returncode != 0:
                print(f"WARNING: fetch {remote} failed: "
                      f"{r.stderr.strip()[-200:]}")
            else:
                print(f"fetched {remote} -> {local} "
                      f"({os.path.getsize(local)} bytes)", flush=True)

        # Read the markers back with the SDP's own traceprinter
        # (host tool) — the same ground-truth oracle the earlier
        # stages used — and count USER records with our own parser.
        if os.path.exists(kev_local):
            tp = os.path.expanduser(
                "~/qnx800/host/linux/x86_64/usr/bin/traceprinter")
            r = sh([tp, "-f", kev_local], timeout=120)
            markers = [ln for ln in r.stdout.splitlines()
                       if "USREVENT" in ln]
            with open(os.path.join(LOGS_OUT,
                                   "secpol-enforced.markers.txt"),
                      "w") as fh:
                fh.write("\n".join(markers) + "\n")
            print(f"traceprinter USREVENT lines: {len(markers)}")
            for ln in markers:
                print("  " + ln[:150])
            sys.path.insert(0, os.path.join(ROOT, "tools"))
            import kevparse
            kf = kevparse.parse(kev_local)
            n_user = sum(1 for e in kf.events if e.cls == 6)
            print(f"parser: {len(kf.events)} events, "
                  f"USER-class records: {n_user}, "
                  f"buffer check ok: {kf.buffer_crosscheck_ok}")
        sh(["ssh", "-O", "exit", "-o",
            "ControlPath=/tmp/ipclens-ssh-mux", "root@localhost"],
           timeout=15)
        print("SECPOL HOST RUN DONE")
        return 0
    finally:
        shutdown_qemu()
        print("QEMU shut down", flush=True)


if __name__ == "__main__":
    sys.exit(main())
