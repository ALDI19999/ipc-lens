# IPC Lens

**Deterministic IPC analysis for real QNX 8.0 kernel traces** — deadlock
detection, priority-inversion analysis, and a patch loop with a
deterministic verification gate, built
entirely on genuine `tracelogger` captures.

*QNX Global Hackathon — Developer Tooling & Host Tools. Solo project by
ALDI FERDIANSYAH.*

> **For judges — the whole claim in 20 seconds.** Every trace in this
> repository is a genuine QNX 8.0 `tracelogger` capture (x86_64 target
> under QEMU; no synthetic fixtures), and one command re-derives the
> headline numbers from those captures on a plain Linux host — no SDP,
> no license, no API key:
>
> ```sh
> git clone https://github.com/ALDI19999/ipc-lens.git && cd ipc-lens
> make judge   # 117/117 assertions + negative-control 13/13, JUDGE PATH OK
> ```
>
> 117/117 assertions (parser 10, detectors 37, report 28, bench gate 12,
> swimlane 15, recommender 15), then 13/13 invented or corrupted `.kev`
> files rejected or caught by the EOF/BUFFER invariants
> (false-positive rate 0/13) while the genuine trace is
> still accepted. Measured 60.5 s wall on our VM (9 Dec; expect roughly
> 1–2 minutes depending on host). The from-scratch parser walks 19,578
> events ending exactly at EOF; the deterministic detectors are the only
> source of findings, and a patch counts as verified only when a
> re-captured trace shows the findings gone **and** blocking dropped.
> On the bench pair blocking fell 3,754,282,185 → 726,405 kernel cycles
> and the labelled edge went silent, but one background inversion
> finding remained (findings 1 → 1), so the gate correctly withholds
> "verified" there — published in
> `bench/logs/verification-fixed-vs-inherit.txt`, not hidden. The `/dev/ipcctl` agent and the
> kernel-enforced security policy were proven on the live QEMU guest;
> physical aarch64 is explicitly unverified — see
> [`docs/AARCH64.md`](docs/AARCH64.md).
>
> **Video:** https://youtu.be/ffTMYV-NOTY ·
> **Criterion map (Stage Two, equal weight):**
> [`docs/JUDGES.md`](docs/JUDGES.md#criterion-map-stage-two-equal-weight) ·
> **Bench verdicts and honesty notes:** same file, right below the map.
> **Video guide:** [0:05](https://youtu.be/ffTMYV-NOTY?t=5) `make test-host`, 117/117 on the genuine captures · [0:16](https://youtu.be/ffTMYV-NOTY?t=16) inversion report · [0:36](https://youtu.be/ffTMYV-NOTY?t=36) AI drafter (recommendation only; the deterministic detector stays the only source of findings) · [0:48](https://youtu.be/ffTMYV-NOTY?t=48) trace authenticity · [1:02](https://youtu.be/ffTMYV-NOTY?t=62) bench verdict gate · [1:09](https://youtu.be/ffTMYV-NOTY?t=69) deadlock + swimlane · [1:23](https://youtu.be/ffTMYV-NOTY?t=83) on-target markers · [1:30](https://youtu.be/ffTMYV-NOTY?t=90) secpol enforced by the kernel.
> **Gallery:** [`docs/gallery/`](docs/gallery/) — the 7 stills from the
> video (trace authenticity, bench verdicts, deadlock, swimlane, agent
> markers, secpol), each re-derivable by the commands above.

---

## First, the evidence: every trace in this repository is real

Open any trace here in a hex editor. A genuine QNX tracelogger capture
begins with the kernel's own ASCII header:

```
TRACE_HEADER_BEGIN::TRACE_DATE::Tue Dec  1 13:44:04 2026
TRACE_VER_MAJOR::2  TRACE_VER_MINOR::01  TRACE_LITTLE_ENDIAN::TRUE
TRACE_ENCODING::16 byte events  TRACE_SYS_RELEASE::8.0.0
TRACE_MACHINE::x86pc  TRACE_KERNEL_VERSION::2.8.0
TRACE_FILE_NAME::/dev/shmem/tracebuffer.kev
TRACE_TRACELOGGER_ARGS::tracelogger -w -s 3
TRACE_HEADER_END::
```

Our reference capture, [`traces/first.kev`](traces/first.kev) (316,148 bytes,
SHA-256 `a3fd9d4f8f3c9fc42cbac17eb731f4d849f1477fa2b55f3b557d0bba3bdd4c58`),
was recorded by `tracelogger` on a real QNX 8.0.0 x86_64 target and is read
back by the SDP's own `traceprinter` (19,747 lines of kernel events).

> **Every trace in this repository is a genuine tracelogger capture from a
> real QNX 8.0 target — no synthetic fixtures.**

Our parser *rejects* files that do not carry the genuine tracelogger header.
That check is part of the test suite, on purpose.

## Verify it yourself — no license, no SDP, no API key

```sh
git clone https://github.com/ALDI19999/ipc-lens.git && cd ipc-lens
make judge              # 117/117 assertions + negative-control 13/13
make negative-control   # the 13/13 forged/corrupted corpus alone
```

Prerequisites: `make` and Python 3 (stdlib only; CI runs 3.12 on
Ubuntu — see `.github/workflows/ci.yml`). No pip installs.

Honesty boundary: the header check is a *format* gate, not cryptographic
proof of origin — a copied ASCII header cannot be distinguished by any
parser. Provenance of the committed captures rests on the published
SHA-256, the EOF/`CONTROL:BUFFER` invariants, and the SDP
`traceprinter` cross-check, not on the header alone.

Synthetic model graphs and a local stub HTTP server exist only inside
unit tests (`tests/test_detect.py`, `tests/test_recommend.py`) to test
detector/recommender logic; they are never trace evidence — every
`.kev` file in this repository is a genuine capture, and the
negative-control corpus proves invented headers are rejected.

`make judge` replays the committed genuine captures through the parser and
detectors and checks **117/117 assertions** (parser 10, detectors 37,
report 28, bench gate 12, swimlane 15, recommender 15), then rejects
**13/13** invented/corrupted `.kev` files (false-positive rate 0/13,
including an invented `QNXKEV80` magic and tampered version/endian/
encoding/syspage-length header fields) while the genuine trace is still
accepted. Corrupted-event cases are caught by the EOF/`CONTROL:BUFFER`
invariants rather than the header check, and the corpus prints which
mechanism caught each case. Suites run concurrently and the runner
prints its wall time
(measured 60.5 s wall on our VM on 9 Dec, vs 94.4 s sequential;
expect roughly 1–2 minutes depending on host). `make test-host` runs the same 117 assertions
sequentially.

This replays `traces/first.kev` through our own parser
([`tools/kevparse.py`](tools/kevparse.py)) on a plain Linux host and checks:

- the genuine `TRACE_HEADER_BEGIN` header and QNX 8.0.0 provenance fields;
- that an invented-magic file is rejected instead of parsed;
- that the 16-byte event walk ends **exactly at EOF** (19,578 events);
- that the sum of `num_events` over all `CONTROL:BUFFER` records equals the
  number of events walked — an internal consistency proof of the parse;
- that THREAD and COMM (message-passing) events decode, including
  `SND_MESSAGE` / `REC_MESSAGE` / `REPLY_MESSAGE`.

```sh
make analyze           # JSON summary: header, per-class/event counts, duration
make threads           # per-thread state-event breakdown
```

## What IPC Lens does

`tracelogger` and System Profiler stop at raw kernel events. IPC Lens adds
the semantic layer they don't provide:

1. **Parse** genuine `.kev` captures (format per SDP 8.0 `sys/trace.h`;
   header → syspage → fixed 16-byte records; 64-bit timestamps rebuilt from
   `CONTROL:TIME`).
2. **Reconstruct** IPC state: thread states (RUNNING / READY / SEND-blocked /
   RECEIVE-blocked / REPLY-blocked), message flow between processes.
3. **Detect**, deterministically: IPC deadlock (wait-for graph cycles via
   Tarjan SCC), priority inversion (including the documented
   `_NTO_CHF_FIXED_PRIORITY` channel case, which disables priority
   inheritance), and APS anomalies (a measured census of the kernel's
   APS event family — see the APS note under Honest limitations).
   *The deterministic detector is the only source of findings.*
4. **Close the loop**: the finding's causal chain drives a concrete patch
   recommendation — the shipped CLI uses rule-based templates and runs
   100% offline, and an AI drafter is wired in (`--drafter ai`, any
   OpenAI-compatible endpoint; demonstrated live against Nemotron on the
   bench findings, falling back to the offline templates with an
   explicit label); the patch is applied, a new trace is captured, and
   the before/after diff is checked deterministically. A recommendation
   only counts as *verified* when the after-trace shows the findings
   gone and measured blocking dropped (§6 gate in `src/report.py`);
   the bench pair meets the blocking half only (see judge summary), so
   it is reported as not verified.
5. **Show it**: a thread-state swimlane timeline (`make swimlane`, design
   §8.1) renders every thread's RUNNING/READY/blocked segments plus the
   IPC dependency arrows — the deadlock pair and the inversion window are
   visible at a glance (example: `docs/swimlane-deadlock.html`).
6. **Mark it on-target**: the `/dev/ipcctl` agent (`agent/`, design §8.2)
   stamps scenario boundaries into the same kernel trace stream from the
   guest (`BEGIN`/`CHID`/`MARK`/`END`), and runs least-privilege: it
   denies + locks its own unneeded procmgr abilities at startup, and
   the secpol policy of design §8.3 is compiled into the guest IFS
   and enforced by the kernel (see Status).

Design: [`docs/DESAIN-IPCLENS.md`](docs/DESAIN-IPCLENS.md) ·
Judge guide: [`docs/JUDGES.md`](docs/JUDGES.md) ·
aarch64 evidence boundary: [`docs/AARCH64.md`](docs/AARCH64.md) ·
Bench plan: [`bench/README.md`](bench/README.md)

## Honest limitations (for now)

- **Physical aarch64 is unverified.** The parser/detectors are pure Python 3
  stdlib with an endian-explicit wire format, verified on an x86_64 host;
  we have no Raspberry Pi 5 + QNX image, so we claim arch-independent host
  analysis, **not** a physical aarch64 target capture — the genuine capture
  is QNX 8.0 x86_64 (QEMU). Full boundary: [`docs/AARCH64.md`](docs/AARCH64.md).

- Parser targets tracelogger format v2.01 (`TRACE_VER_MAJOR 2`), little-endian,
  16-byte-event encoding — the format our QNX 8.0.0 target emits.
- Latency figures, when published, come only from kernel timestamps inside
  the trace; our captures are made under QEMU TCG emulation, and that caveat
  will be stated wherever the numbers appear. An offline analyzer never
  claims "real-time detection latency".
- Detector coverage is proven scenario-first against a ground-truth
  bench (4 fault classes + negative controls); the bench publishes false
  positives and missed cases, not just successes — see the verdict table
  in `docs/JUDGES.md`. APS is evaluated by measurement, not by
  design-level waiver: the detector censuses the whole APS event
  family (`_NTO_TRACE_SYS_APS_*`) in the SYSTEM class and derives
  its verdict from the counts — a kernel `APS_BNKR` event would be a
  finding; zero APS events is a measured negative (`not_present`).
  On SDP 8.0 that negative is the only reachable state: the SDP
  ships no APS programming interface or utility (no `sched_aps.h`,
  no `aps` utility, no APS guide), so partitions cannot be
  configured on this target. Per-partition budget percentages are
  not decoded — SDP 8.0 publishes no payload layout for APS trace
  events — so counts are reported, never invented fields.

## Status (14 Dec 2026)

- ✅ `.kev` parser — verified end-to-end on real captures (see above).
- ✅ Wait-for graph + deadlock / priority-inversion detectors — bench
  verdicts: class A MATCH, class B MATCH (process-level closure,
  labelled as such), class C MATCH, class D MATCH (measured negative —
  APS census all-zero, see the APS note above), both negative
  controls MATCH/PASS with the one background false positive published,
  not hidden. Server-thread resolution on `first.kev`: **155/155**.
- ✅ Ground-truth bench corpus + verdict gate in `make judge`
  (**117/117 checks green**: parser 10, detectors 37, report 28, bench 12,
  swimlane 15, recommender 15) **+ negative-control 13/13**
  forged/corrupted files rejected or invariant-caught,
  false-positive rate 0/13.
- ✅ Swimlane timeline (text + static HTML/SVG) from the same model.
- ✅ `/dev/ipcctl` target agent — proven live in the QEMU guest:
  markers land in the capture as USER-class events, read back by both
  our parser and the SDP `traceprinter`.
- ✅ Least privilege, two independent layers, both proven on the live
  target: (1) `procmgr_ability()` lock-down (spawn/fork → EPERM after
  deny; lock behaviourally one-way). (2) The secpol policy
  (`agent/ipcctl.secpol`) is **enforced**: the guest IFS was rebuilt
  with the compiled policy at `/proc/boot/secpol.bin` plus
  `secpolpush`; after the push, the kernel refused a
  `restricted_t` agent's `resmgr_attach` of `/dev/ipcctl`
  (`Operation not permitted`) and a `restricted_t` client's `open()`
  of the agent (EPERM at connect), while the `bench_t` client —
  holder of the policy's only channel-connect grant — worked
  normally, and BEGIN/MARK/END markers were stamped and traced under
  the enforced policy (`bench/logs/secpol-enforced.log`).
