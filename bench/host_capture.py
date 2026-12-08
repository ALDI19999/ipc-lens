#!/usr/bin/env python3
"""host_capture.py — boot the QNX 8.0 QEMU guest and capture bench traces.

Reuses the proven Dec-1 recipe (see sdp/evidence/qemu-boot-command.txt
and qemu-serial-session.log):

  * QEMU (TCG) from sdp/work/qnx-target, serial on a unix socket,
    user networking with hostfwd tcp::2222-:22.
  * The boot-time sshd crashes on this image; sshd is (re)started over
    the serial console with OPENSSL_ia32cap=0, after which key-based
    ssh/scp as root works (the guest disk already carries the host's
    ed25519 key in /data/home/root/.ssh/authorized_keys).
  * Each scenario runs under bench/guest_run.sh inside the guest;
    the resulting .kev + scenario log are scp'd back into
    traces/bench/ and bench/logs/.

Usage:
    python3 bench/host_capture.py deadlock inversion-fixed \
        inversion-inherit healthy bottleneck

Scenario table (name -> binary, guest seconds, args):
    deadlock          bench_deadlock    8
    inversion-fixed   bench_inversion   9  fixed
    inversion-inherit bench_inversion   9  inherit
    healthy           bench_healthy     7
    bottleneck        bench_bottleneck  9
    aps               bench_aps         9
"""

import os
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.expanduser("~/workspace/qnx-global/sdp/work")
TARGET = os.path.join(WORK, "qnx-target")
SERIAL_SOCK = os.path.join(WORK, "serial.sock")
MON_SOCK = os.path.join(WORK, "monitor.sock")
TRACES_OUT = os.path.join(HERE, "..", "traces", "bench")
LOGS_OUT = os.path.join(HERE, "logs")

SCENARIOS = {
    "deadlock": ("bench_deadlock", 8, []),
    "inversion-fixed": ("bench_inversion", 9, ["fixed"]),
    "inversion-inherit": ("bench_inversion", 9, ["inherit"]),
    "healthy": ("bench_healthy", 7, []),
    "bottleneck": ("bench_bottleneck", 9, []),
    "aps": ("bench_aps", 9, []),
}

# The guest's authorized_keys holds sdp/work/guest_key (installed
# Dec 1); the host VM's default key changed when the VM was replaced.
GUEST_KEY = os.path.join(WORK, "guest_key")
SSH = ["ssh", "-p", "2222", "-o", "StrictHostKeyChecking=no",
       "-o", "UserKnownHostsFile=/dev/null", "-o", "ConnectTimeout=10",
       "-o", "IdentitiesOnly=yes", "-i", GUEST_KEY, "root@localhost"]
SCP = ["scp", "-P", "2222", "-o", "StrictHostKeyChecking=no",
       "-o", "UserKnownHostsFile=/dev/null",
       "-o", "IdentitiesOnly=yes", "-i", GUEST_KEY]


def sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def ssh_ok():
    r = sh(SSH + ["true"], timeout=20)
    return r.returncode == 0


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
                    end = time.time() + 0.4  # trailing-quiet window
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
        "-kernel", "output/ifs.bin",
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
    err = open(os.path.join(HERE, "logs", "qemu-stderr.log"), "wb")
    proc = subprocess.Popen(cmd, cwd=TARGET, stdout=err, stderr=err)
    deadline = time.time() + 30
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"QEMU exited early rc={proc.returncode}")
        if os.path.exists(SERIAL_SOCK):
            return proc
        time.sleep(0.5)
    raise RuntimeError("serial socket never appeared")


def main():
    names = sys.argv[1:] or ["deadlock"]
    for n in names:
        if n not in SCENARIOS:
            print(f"unknown scenario {n}; known: {sorted(SCENARIOS)}")
            return 2
    os.makedirs(TRACES_OUT, exist_ok=True)
    os.makedirs(LOGS_OUT, exist_ok=True)

    if not ssh_ok():
        print("booting QEMU guest...", flush=True)
        boot_qemu()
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

    # Push binaries + guest runner.
    files = [os.path.join(HERE, "guest_run.sh")]
    for n in names:
        files.append(os.path.join(HERE, "bin", SCENARIOS[n][0]))
    r = sh(SCP + files + ["root@localhost:/tmp/"], timeout=120)
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        raise RuntimeError("scp push failed")
    sh(SSH + ["chmod +x /tmp/guest_run.sh /tmp/bench_*"], timeout=30)

    for n in names:
        binary, secs, args = SCENARIOS[n]
        print(f"=== capture {n}: {binary} {' '.join(args)} "
              f"({secs}s trace)", flush=True)
        r = sh(SSH + [f"/tmp/guest_run.sh {n} {secs} /tmp/{binary} "
                      + " ".join(args)], timeout=secs + 120)
        print(r.stdout[-2000:])
        if r.returncode != 0:
            print(r.stderr[-1000:])
            raise RuntimeError(f"guest_run failed for {n}")
        r = sh(SCP + [f"root@localhost:/tmp/{n}.kev",
                      os.path.join(TRACES_OUT, f"{n}.kev"),
                      ], timeout=120)
        if r.returncode != 0:
            raise RuntimeError(f"scp fetch .kev failed for {n}")
        sh(SCP + [f"root@localhost:/tmp/{n}.log",
                  os.path.join(LOGS_OUT, f"{n}.log")], timeout=60)
        size = os.path.getsize(os.path.join(TRACES_OUT, f"{n}.kev"))
        print(f"=== {n}.kev captured: {size} bytes", flush=True)
    print("ALL CAPTURES DONE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
