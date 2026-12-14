#!/usr/bin/env python3
"""Bench corpus verdict gate for IPC Lens — host-side, no QNX SDP.

Replays the six genuine QEMU guest captures in traces/bench/ through
the full parser + detector stack and asserts the verdict of every
bench class against the GROUND TRUTH FROM THE GENERATING HARNESS
(design §7.2: labels come from the harness, never from the detector).
Harness pid maps are in bench/logs/*.log:

  deadlock.log:          BENCH_DEADLOCK A=1249304 B=1249305
  inversion-fixed.log:   S=1429530 H=1429535 (channel FIXED_PRIORITY)
  inversion-inherit.log: S=1626139 H=1626144 (inheritance active)
  healthy.log:           S=1830940, 2 clients, 20 clean exchanges
  bottleneck.log:        S=2015261, 4 clients x 3 requests, no cycle
  aps.log:               burst workload; APS census measured negative

Expected verdicts (build-logs/ipc-lens-benchfix-7des.md):
  A  inversion-fixed   MATCH  inversion finding on the labelled H->S edge
  B  deadlock          MATCH  deadlock finding over {A, B}, level=process
  C  bottleneck        MATCH  detectors silent (long blocks, no cycle)
  D  aps               MATCH  measured negative: APS census all-zero
                              (status not_present), detectors silent
  Neg-1 healthy        MATCH  detectors silent
  Neg-2 inherit        PASS   labelled H->S edge silent; the single
                              background finding (client 282642:7 ->
                              procnto 1:14) is a disclosed false
                              positive on an unlabelled system edge,
                              published per design §7.2 — asserted here
                              so it can never silently grow or shrink.

Run via:  make bench-check   (also part of make test-host)
"""

import os
import sys

BASE = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(BASE, "tools"))
sys.path.insert(0, os.path.join(BASE, "src"))

import kevparse  # noqa: E402
import detect  # noqa: E402

BENCH = os.path.join(BASE, "traces", "bench")

failures = []
verdicts = []


def check(name, cond, detail=""):
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}")
    if not cond:
        failures.append(name)


def verdict(cls, name, ok, detail):
    verdicts.append((cls, name, "MATCH/PASS" if ok else "MISS/FAIL",
                     detail))
    return ok


def load(name):
    kf = kevparse.parse(os.path.join(BENCH, f"{name}.kev"))
    check(f"{name}: parser invariants (walk == BUFFER sum, EOF, classes)",
          kf.buffer_crosscheck_ok and kf.walk_ends_at_eof
          and sum(1 for e in kf.events if e.cls > 21) == 0,
          f"(walked={len(kf.events)}, sum={kf.buffer_events_total})")
    return detect.analyze(kf)


def inv_on(a, client_pid, server_pid):
    return [v for v in a["inversions"]
            if v["client"][0] == client_pid
            and v["server"][0] == server_pid]


def main():
    # --- Class B: deadlock (the 7 Des bench fix) -------------------------
    a = load("deadlock")
    dl = a["deadlocks"]
    labelled = [d for d in dl
                if {e["client"][0] for e in d["edges"]}
                | {e["server"][0] for e in d["edges"]}
                == {1249304, 1249305}]
    ok = verdict("B", "deadlock",
                 len(dl) == 1 and len(labelled) == 1
                 and labelled[0]["level"] == "process"
                 and len(a["inversions"]) == 0,
                 f"deadlocks={len(dl)}, labelled={len(labelled)}, "
                 f"level={labelled[0]['level'] if labelled else '-'}, "
                 f"inversions={len(a['inversions'])}")
    check("B deadlock: MATCH (process-level cycle over harness pids)",
          ok)

    # --- Class A: inversion on a FIXED_PRIORITY channel ------------------
    a = load("inversion-fixed")
    labelled = inv_on(a, 1429535, 1429530)
    ok = verdict("A", "inversion-fixed",
                 len(labelled) == 1 and len(a["inversions"]) == 1
                 and len(a["deadlocks"]) == 0,
                 f"labelled H->S findings={len(labelled)}, "
                 f"total inversions={len(a['inversions'])}")
    check("A inversion-fixed: MATCH (finding on labelled H->S edge)", ok)

    # --- Neg-2: same workload, inheritance active -------------------------
    a = load("inversion-inherit")
    labelled = inv_on(a, 1626144, 1626139)
    background = [v for v in a["inversions"]
                  if v["client"] == [282642, 7] and v["server"] == [1, 14]]
    ok = verdict("Neg-2", "inversion-inherit",
                 len(labelled) == 0 and len(a["inversions"]) == 1
                 and len(background) == 1 and len(a["deadlocks"]) == 0,
                 f"labelled H->S findings={len(labelled)} (must be 0), "
                 f"disclosed background findings={len(background)}")
    check("Neg-2 inversion-inherit: PASS (labelled edge silent)", ok)

    # --- Class C: bottleneck, long blocks, no cycle -----------------------
    a = load("bottleneck")
    ok = verdict("C", "bottleneck",
                 len(a["deadlocks"]) == 0 and len(a["inversions"]) == 0,
                 f"deadlocks={len(a['deadlocks'])}, "
                 f"inversions={len(a['inversions'])}")
    check("C bottleneck: MATCH (no false deadlock/inversion)", ok)

    # --- Neg-1: healthy session -------------------------------------------
    a = load("healthy")
    ok = verdict("Neg-1", "healthy",
                 len(a["deadlocks"]) == 0 and len(a["inversions"]) == 0,
                 f"deadlocks={len(a['deadlocks'])}, "
                 f"inversions={len(a['inversions'])}")
    check("Neg-1 healthy: MATCH (detectors silent)", ok)

    # --- Class D: APS workload ---------------------------------------------
    # The harness generated a bursty workload; the trace is the
    # evidence. The APS evaluation is a MEASURED verdict: the census
    # of the whole APS event family (sys/trace.h _NTO_TRACE_SYS_APS_*)
    # over the capture's SYSTEM class must be all-zero and the status
    # "not_present" — SDP 8.0 ships no APS interface with which the
    # guest could have run partitions (see detect.evaluate_aps). If a
    # future capture ever contains APS_BNKR events, this gate fails
    # loudly instead of silently re-labelling the class.
    a = load("aps")
    ok = verdict("D", "aps",
                 a["aps"]["status"] == "not_present"
                 and a["aps"]["aps_events_total"] == 0
                 and all(v == 0 for v in a["aps"]["census"].values())
                 and len(a["aps"]["findings"]) == 0
                 and len(a["deadlocks"]) == 0
                 and len(a["inversions"]) == 0,
                 f"aps={a['aps']['status']}, "
                 f"aps_events={a['aps']['aps_events_total']} of "
                 f"{a['aps']['system_events_total']} SYSTEM, "
                 f"deadlocks={len(a['deadlocks'])}, "
                 f"inversions={len(a['inversions'])}")
    check("D aps: MATCH (measured negative — APS census all-zero)", ok)

    print()
    print("BENCH VERDICT TABLE (labels: generating harness, "
          "bench/logs/*.log)")
    for cls, name, v, detail in verdicts:
        print(f"  {cls:5s} {name:18s} {v:10s} {detail}")
    print()
    if failures:
        print(f"test-bench: {len(failures)} FAILURE(S): {failures}")
        return 1
    print("test-bench: ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
