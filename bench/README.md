# Bench — ground-truth corpus plan

The bench measures the detectors against **real `.kev` captures whose labels
come from the generating harness, never from the detector itself**.

## Corpus (target)

| Class | Scenario | Expected detector behaviour |
|---|---|---|
| A | True priority inversion: shared server created with `_NTO_CHF_FIXED_PRIORITY` (inheritance off) + low-priority flooder + medium-priority CPU hog; emergency-stop client starves | Inversion finding; after the one-line fix (remove the flag) the same scenario must re-measure with bounded blocking |
| B | IPC deadlock: cyclic MsgSend waits between processes | Wait-for cycle reported (Tarjan SCC) |
| C | Server bottleneck / starvation without inversion | Bottleneck finding, no inversion claim |
| D | APS / adaptive-partitioning anomaly | Partition budget anomaly reported |
| N1 (negative control) | Normal session, no fault injected | Detector silent |
| N2 (negative control) | Same shape as A but default channel (inheritance on) | Detector silent on inversion |

## What gets published

- Per-class: detected / missed, false positives on the negative controls.
- At least one missed or imperfect case, with cause analysis. (Honesty is
  the strategy: a bench that only shows successes proves nothing.)
- Blocking-time figures computed **only** from kernel timestamps inside the
  traces (cycles / `TRACE_CYCLES_PER_SEC`), with the QEMU-TCG caveat stated
  next to every number. No "detection latency" claims — this is an offline
  analyzer.

## Status (7 Dec 2026 — bench stage log:
## ../../build-logs/ipc-lens-bench-7des.md; fix stage log:
## ../../build-logs/ipc-lens-benchfix-7des.md)

The verdicts below are enforced as a regression gate: `make bench-check`
(part of `make test-host`) replays all six captures and asserts every
verdict against the harness labels.

- ✅ Reference capture `traces/first.kev` (normal boot/session, class N1-like)
  committed and parser-verified.
- ✅ Harness built: `src/bench_*.c` (deadlock, inversion fixed/inherit,
  bottleneck, healthy, APS workload) cross-compiled with qcc
  (`build.sh`); guest runner `guest_run.sh`; host driver
  `host_capture.py` (boots the QEMU guest, drives captures over ssh).
- ✅ Captures taken in the real QEMU guest (`traces/bench/*.kev`):
  deadlock, inversion-fixed, inversion-inherit, healthy, bottleneck,
  aps — all parser-validated (BUFFER cross-check + EOF alignment).
- Results vs ground truth (labels from the harness, never the detector):
  - **A (inversion, fixed-priority): MATCH.** 1 finding on the injected
    H->S edge; detector blocking 3,754,282,185 cycles vs the client's
    self-measured 3,754,696,995 (Δ ≈ 0.011%).
  - **B (deadlock): MATCH** (was a published MISS at the bench stage;
    fixed 7 Dec, see the fix stage log). Both wait-for legs stay
    unresolved at thread level — traceprinter-verified, the receiving
    process has zero THRECEIVE events in the capture (its MsgReceive
    found the kick already queued, and it never receives again) — so
    the detector closes the cycle at process level and the finding is
    labelled `cycle_level: process`, confidence medium, never dressed
    up as a thread-level cycle.
  - **C (bottleneck): MATCH.** 0 deadlock, 0 inversion — long waits
    are not mislabeled.
  - **D (APS): MATCH (measured negative).** Workload captured; the
    APS evaluation censuses the whole APS event family in the
    capture's SYSTEM class — 0 APS events among 5,044 SYSTEM events,
    status `not_present`. SDP 8.0 ships no APS programming interface
    or utility, so the guest cannot run partitions; the verdict is a
    census result, and the bench gate fails loudly if an APS_BNKR
    event ever appears in this capture.
  - **N1 (healthy): MATCH.** 0 findings.
  - **N2 (inheritance on): PASS on the labeled edge** (detector silent
    on H->S; H blocked 0.021 s vs 2.509 s in class A). One unrelated
    background finding on a guest-system edge (client -> procnto,
    726,405 cycles) is disclosed in the stage log, not hidden.
