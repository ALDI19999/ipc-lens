# JUDGES.md — IPC Lens judge path

```sh
make judge
```

One command: the full 117/117 assertion suite on the genuine trace **plus**
the negative-control corpus (13/13 invented/corrupted files rejected
or caught by the EOF/BUFFER invariants, false-positive rate 0/13),
ending with `JUDGE PATH OK`. No SDP, no license,
no API key. Timing, measured honestly: the suites took 94.4 s run
sequentially on our VM, so `make judge` runs the independent suites
concurrently (measured 60.5 s wall on the same VM, 9 Dec) and prints its
own wall time — expect roughly 1–2 minutes depending on host.
`make negative-control` runs the 13/13 corpus alone.


## The one command that verifies the main claim

```sh
make test-host
```

No QNX SDP, no license, no API key. It replays genuine QNX 8.0
`tracelogger` captures through our own parser and detectors and checks
**117/117 assertions** (parser 10, detectors 37, report 28, bench gate 12,
swimlane 15, recommender 15): the parse of `traces/first.kev` is exact (19,578 events
walked, ending exactly at EOF, `CONTROL:BUFFER` cross-check matching to
the event), and every bench verdict below is re-derived from the
committed captures, not copied from a table.

## Criterion map (Stage Two, equal weight)

| Criterion | Evidence in this repo |
|---|---|
| Technological Implementation | Genuine QNX 8.0 `tracelogger` captures only; from-scratch `.kev` parser ending exactly at EOF (19,578 events); Tarjan SCC deadlock + `_NTO_CHF_FIXED_PRIORITY` inversion detectors; `make judge` 117/117 + negative-control 13/13; `/dev/ipcctl` resource-manager agent and enforced secpol on the live guest |
| Design | One judge command (`make judge`, no SDP/license/API key); swimlane timeline (text + static HTML/SVG); deterministic patch recommendation with an explicit verified/not-verified gate |
| Potential Impact | Works on any QNX 8.0 application from its kernel trace alone — no target code changes — answering who waits on whom, for how long, and whether a fix measurably dropped blocking (3,754,282,185 → 726,405 kernel cycles on the bench pair; findings stayed 1 → 1 there, so the gate withholds "verified" — see honesty notes) |
| Innovation & AI Creativity | Deterministic detector is the only source of findings; AI is confined to drafting patch recommendations behind the same interface (offline rule templates ship in the CLI), and a fix counts as verified only when the re-captured trace shows findings gone and blocking dropped |
| QNX-specific bonus | Native message passing reconstruction, resource manager (`/dev/ipcctl`), microkernel wait-for graph, least-privilege abilities lock-down, and kernel-enforced security policy |


## Bench verdicts — final (7 Dec 2026)

Ground-truth bench (design §7): four fault classes + two negative
controls, each captured on a real QNX 8.0 target (QEMU TCG) with the
fault injected by a labelled harness process.

| Class | Scenario | Verdict |
|---|---|---|
| A | Priority inversion, `_NTO_CHF_FIXED_PRIORITY` channel | **MATCH** — exactly 1 finding, on the labelled edge |
| B | IPC deadlock A⇄B | **MATCH** — 1 finding, `cycle_level: process` (see honesty note) |
| C | Bottleneck (no fault) | **MATCH** — 0 findings |
| D | APS partition scenario | **MATCH (measured negative)** — APS evaluation censuses the whole APS event family: 0 APS events among 5,044 SYSTEM events → status `not_present`; SDP 8.0 ships no APS interface, so no partition activity is reachable on this target |
| Neg-1 | Healthy IPC | **MATCH** — 0 findings |
| Neg-2 | Inversion with priority inheritance (should stay silent) | **PASS** on the labelled edge — plus 1 background finding on an unrelated procnto edge, published below, not hidden |

Server-thread resolution (backward-window fallback included):
`first.kev` **155/155 edges**; bench captures 554–660 resolved per
capture with 4–5 via the backward window each — full table in
`bench/logs/` and the build logs.

**Honesty notes, because they are the point of this project:**

- Class B's deadlock has one leg that is *structurally* unresolvable
  from the trace (the server thread never entered RECEIVE-blocked —
  the message was already queued). The finding is therefore closed at
  **process level** and labelled `cycle_level: process` with medium
  confidence, never dressed up as a thread-level cycle.
- Neg-2's background finding (edge 282642:7 → 1:14) is a real pattern
  in a system process that the harness did not plant. It is counted,
  located, and left in the published reports.
- The before/after verification pair (`bench/logs/
  verification-fixed-vs-inherit.txt`): removing
  `_NTO_CHF_FIXED_PRIORITY` cut the measured block from
  3,754,282,185 to 726,405 kernel cycles and silenced the labelled
  edge, but total findings stayed 1 → 1 (the Neg-2 background
  finding), so the §6 gate — findings gone **and** blocking down —
  reports `findings resolved: NO`. We publish that verdict instead
  of calling the bench pair a verified patch.

## What to look at

1. `README.md` — opens with the trace-authenticity evidence (the real
   `TRACE_HEADER_BEGIN::…` header). Our traces are genuine kernel
   captures, and the parser rejects files that are not.
2. `make analyze` — a capture decoded: event census, trace duration
   from kernel timestamps.
3. `make swimlane TRACE=traces/bench/deadlock.kev FOCUS=1` — the
   deadlock pair floated to the top lanes, one REPLY-blocked, one
   SEND-blocked, for the rest of the capture. Pre-rendered example:
   `docs/swimlane-deadlock.html`.
4. `agent/` — the `/dev/ipcctl` target agent: scenario markers stamped
   into the trace itself (read back as USER events by our parser and
   by the SDP `traceprinter`), a `procmgr_ability()` negative test
   that passes on the live target (spawn/fork → EPERM, lock one-way),
   and a secpol policy that is **enforced**: the guest IFS was
   rebuilt with the compiled policy at `/proc/boot/secpol.bin` plus
   `secpolpush`; after the push the kernel refused a `restricted_t`
   agent's attach of `/dev/ipcctl` and a `restricted_t` client's
   connect (both EPERM), while the granted `bench_t` client worked —
   `agent/README.md` and `bench/logs/secpol-enforced.log` show the
   evidence.

## Where the numbers come from

Every number in this project is computed from kernel timestamps inside
real `.kev` captures by the deterministic analyzer. Patch drafts come
from the recommender (rule-based templates in the shipped CLI; an AI
drafter is wired in — `--drafter ai`, demonstrated live against a real
model, falling back to the offline templates with an explicit label) —
drafts never produce findings
or measurements, and the §6 verification gate alone decides whether a
patch counts as verified.
Captures are made under QEMU TCG emulation; durations are relative
before/after figures on an identical environment, never real-time
latency claims.
