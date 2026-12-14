#!/usr/bin/env python3
"""Judge path: run every host-side suite plus the negative control.

The suites are independent processes replaying committed genuine QNX 8.0
captures, so they run concurrently; every assertion is identical to the
sequential `make test-host` run. Exit code is non-zero if any suite fails.
"""
import concurrent.futures
import subprocess
import sys
import time

SUITES = [
    ("parser", "tests/test_host.py", 10),
    ("detectors", "tests/test_detect.py", 37),
    ("report", "tests/test_report.py", 28),
    ("bench gate", "tests/test_bench.py", 12),
    ("swimlane", "tests/test_swimlane.py", 15),
    ("recommender", "tests/test_recommend.py", 15),
    ("negative-control", "tests/test_negative_control.py", 13),
]


def run(suite):
    name, path, _ = suite
    start = time.time()
    proc = subprocess.run(
        [sys.executable, path], capture_output=True, text=True
    )
    return name, proc.returncode, time.time() - start, proc.stdout, proc.stderr


def main():
    start = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(SUITES)) as pool:
        results = list(pool.map(run, SUITES))
    failed = 0
    for (name, _path, count), (_n, rc, elapsed, out, err) in zip(SUITES, results):
        last = (out.strip().splitlines() or [""])[-1]
        # Count the checks the suite actually printed; a suite that
        # silently drops assertions must fail here, not inherit the
        # headline count.
        passed = sum(1 for ln in out.splitlines() if ln.startswith("[PASS]"))
        failed_checks = sum(1 for ln in out.splitlines() if ln.startswith("[FAIL]"))
        count_ok = passed == count and failed_checks == 0
        status = "OK " if rc == 0 and count_ok else "FAIL"
        if rc != 0 or not count_ok:
            failed += 1
            print(out)
            print(err, file=sys.stderr)
            if not count_ok:
                print(f"COUNT MISMATCH {name}: printed {passed} [PASS] / "
                      f"{failed_checks} [FAIL], expected {count} [PASS] / 0 [FAIL]")
        print(f"[{status}] {name}: {passed}/{count} checks printed, {elapsed:.1f}s — {last}")
    total = time.time() - start
    if failed:
        print(f"JUDGE PATH FAILED: {failed} suite(s) failed in {total:.1f}s")
        return 1
    print(
        "JUDGE PATH OK: 117/117 assertions + negative-control 13/13 "
        f"rejected/invariant-caught (false-positive rate 0/13), "
        f"genuine trace traces/first.kev, {total:.1f}s wall"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
