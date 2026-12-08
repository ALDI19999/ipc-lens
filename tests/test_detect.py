#!/usr/bin/env python3
"""Detector tests for IPC Lens — host-side, no QNX SDP/license/API key.

Two layers:
  1. Unit tests over synthetic *model* data (small hand-built wait-for
     graphs and state timelines). Synthetic fixtures are used ONLY at
     this model level — never as fake .kev trace evidence (the project's
     "no synthetic fixtures" rule is about trace evidence).
  2. Integration tests over the committed genuine capture
     (traces/first.kev), asserting the exact decode/correlation numbers
     that were cross-verified against the SDP host traceprinter:
     1,581 KERCALL ENTER events (bijection with its printed lines),
     115/115 process/thread names in order, 155 wait-for edges closing
     as 115 REPLY + 39 MSG_ERROR + 1 open at EOF.

Run via:  make test-host
"""

import os
import sys

BASE = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(BASE, "tools"))
sys.path.insert(0, os.path.join(BASE, "src"))

from kevparse import (  # noqa: E402
    THREAD_STATES,
    kercall_name,
    logical_events,
    parse,
    process_table,
)
from waitfor import Model, Transition, WaitForEdge, build_model  # noqa: E402
from detect import find_deadlocks, find_inversions, tarjan_scc  # noqa: E402

TRACE = os.path.join(BASE, "traces", "first.kev")

failures = []


def check(name, cond, detail=""):
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}")
    if not cond:
        failures.append(name)


# ---------------------------------------------------------------------------
# 1. Unit tests — Tarjan SCC
# ---------------------------------------------------------------------------
def test_tarjan():
    scc = tarjan_scc([1, 2, 3], {1: [2], 2: [3], 3: [1]})
    check("tarjan: 3-cycle is one SCC", len(scc) == 1 and len(scc[0]) == 3,
          f"(got {scc})")
    scc = tarjan_scc([1, 2, 3], {1: [2], 2: [3], 3: []})
    check("tarjan: DAG is all singletons", len(scc) == 3,
          f"(got {len(scc)} components)")
    scc = tarjan_scc([1, 2, 3, 4], {1: [2], 2: [1], 3: [4], 4: [3]})
    check("tarjan: two disjoint cycles",
          sorted(len(c) for c in scc) == [2, 2], f"(got {scc})")


# ---------------------------------------------------------------------------
# 1. Unit tests — deadlock sweep (design §4.1 transient filter)
# ---------------------------------------------------------------------------
def edge(client, server, t0, t1, i0, i1, prio=None):
    return WaitForEdge(client=client, server_pid=server[0], server=server,
                       kind="REPLY", rcvid=0, t_start=t0, t_end=t1,
                       start_index=i0, end_index=i1, client_priority=prio)


def test_deadlocks():
    a, b = (1, 1), (2, 1)
    f = find_deadlocks([edge(a, b, 100, 500, 10, 50),
                        edge(b, a, 200, 600, 20, 60)],
                       cycles_per_sec=1000, trace_end_cycles=10000,
                       trace_end_index=100)
    check("deadlock: overlapping 2-cycle found", len(f) == 1,
          f"(got {len(f)})")
    if f:
        check("deadlock: overlap window exact",
              f[0]["overlap_records"] == 30 and f[0]["overlap_cycles"] == 300
              and f[0]["overlap_seconds"] == 0.3,
              f"(records={f[0]['overlap_records']}, "
              f"cycles={f[0]['overlap_cycles']})")
        check("deadlock: cycle members are the two threads",
              sorted(map(tuple, f[0]["threads"])) == [(1, 1), (2, 1)])
        check("deadlock: resolved-thread cycle labelled level=thread",
              f[0]["level"] == "thread", f"(got {f[0]['level']})")
    f = find_deadlocks([edge(a, b, 100, 500, 10, 50),
                        edge(b, a, 550, 900, 55, 90)],
                       cycles_per_sec=1000, trace_end_cycles=10000,
                       trace_end_index=100)
    check("deadlock: sequential (non-overlapping) cycle NOT reported",
          len(f) == 0, f"(got {len(f)})")
    f = find_deadlocks([edge(a, a, 100, None, 10, None)],
                       cycles_per_sec=1000, trace_end_cycles=10000,
                       trace_end_index=100)
    check("deadlock: self-loop open at EOF reported",
          len(f) == 1 and f[0]["unresolved_at_eof"],
          f"(got {len(f)})")
    f = find_deadlocks([edge(a, b, 100, 500, 10, 50),
                        edge(b, (3, 1), 200, 600, 20, 60)],
                       cycles_per_sec=1000, trace_end_cycles=10000,
                       trace_end_index=100)
    check("deadlock: open chain is not a cycle", len(f) == 0,
          f"(got {len(f)})")


def uedge(client, server_pid, t0, t1, i0, i1):
    """Edge whose server thread is unresolved (server=None)."""
    return WaitForEdge(client=client, server_pid=server_pid, server=None,
                       kind="SEND", rcvid=0, t_start=t0, t_end=t1,
                       start_index=i0, end_index=i1)


def test_deadlock_process_closure():
    # Bench class B shape: both legs unresolved at thread level, both
    # processes single-threaded and fully blocked -> the cycle exists
    # at process level and must be labelled as such.
    e1 = uedge((1, 1), 2, 100, None, 10, None)
    e2 = uedge((2, 1), 1, 200, None, 20, None)
    f = find_deadlocks([e1, e2], cycles_per_sec=1000,
                       trace_end_cycles=10000, trace_end_index=100,
                       known_threads={(1, 1), (2, 1)})
    check("closure: process-level cycle found", len(f) == 1,
          f"(got {len(f)})")
    if f:
        check("closure: labelled level=process, never dressed as thread",
              f[0]["level"] == "process"
              and any(n[1] is None for n in map(tuple, f[0]["threads"])),
              f"(level={f[0]['level']}, threads={f[0]['threads']})")
        check("closure: member edges keep server_resolved=False",
              all(e["server_resolved"] is False for e in f[0]["edges"]))
    # Same shape, but process 2 has a second thread that is NOT
    # blocked: it could service the receive, so no closure may fire.
    f = find_deadlocks([e1, e2], cycles_per_sec=1000,
                       trace_end_cycles=10000, trace_end_index=100,
                       known_threads={(1, 1), (2, 1), (2, 2)})
    check("closure: free thread in server process -> no cycle",
          len(f) == 0, f"(got {len(f)})")
    # Unresolved legs whose processes do not wait on each other.
    e3 = uedge((3, 1), 1, 200, None, 20, None)
    f = find_deadlocks([e1, e3], cycles_per_sec=1000,
                       trace_end_cycles=10000, trace_end_index=100,
                       known_threads={(1, 1), (2, 1), (3, 1)})
    check("closure: open process chain is not a cycle", len(f) == 0,
          f"(got {len(f)})")


# ---------------------------------------------------------------------------
# 1. Unit tests — priority inversion (design §4.2)
# ---------------------------------------------------------------------------
def tr(idx, cyc, thread, state, prio):
    return Transition(index=idx, cycles=cyc, cpu=0, pid=thread[0],
                      tid=thread[1], state=state, priority=prio, policy=2)


def inversion_model(server_late_prio):
    H, S, M = (100, 1), (200, 1), (300, 1)
    trans = [
        tr(0, 0, S, 1, 10),          # S RUNNING at base priority 10
        tr(5, 50, S, 2, 10),         # S READY
        tr(20, 200, M, 1, 15),       # M (medium, 15) RUNNING
        tr(80, 800, M, 2, 15),       # M READY
        tr(90, 900, S, 1, server_late_prio),  # S RUNNING again
        tr(95, 950, S, 2, server_late_prio),
    ]
    e = WaitForEdge(client=H, server_pid=200, server=S, kind="REPLY",
                    rcvid=0, t_start=100, t_end=9000, start_index=10,
                    end_index=100, client_priority=21)
    return Model.from_parts(trans, [e], cycles_per_sec=1000,
                            trace_end_cycles=10000, trace_end_index=200)


def test_inversions():
    m = inversion_model(server_late_prio=10)
    f, stats = find_inversions(m.edges, m)
    check("inversion: classic H/M/S pattern found", len(f) == 1,
          f"(got {len(f)}, stats={stats})")
    if f:
        check("inversion: medium identified with its priority",
              f[0]["mediums"][0]["thread"] == [300, 1]
              and f[0]["mediums"][0]["priority"] == 15)
        check("inversion: fixed-priority suspect flagged, window in seconds",
              f[0]["fixed_priority_suspect"] is True
              and f[0]["window_seconds"] == 8.9)
    m = inversion_model(server_late_prio=21)
    f, _ = find_inversions(m.edges, m)
    check("inversion: inherited priority (S runs at 21) NOT reported",
          len(f) == 0, f"(got {len(f)})")
    m = inversion_model(server_late_prio=10)
    m.transitions = [t for t in m.transitions if t.pid != 300]
    f, _ = find_inversions(m.edges, m)
    check("inversion: no medium thread NOT reported", len(f) == 0,
          f"(got {len(f)})")


# ---------------------------------------------------------------------------
# 2. Integration tests — genuine capture, traceprinter-verified numbers
# ---------------------------------------------------------------------------
def test_real_trace():
    kf = parse(TRACE)
    lev = logical_events(kf)
    enters = [l for l in lev if l.cls == 2 and not (l.ev & 0x80)]
    check("kercall ENTER logical events == traceprinter lines (1581)",
          len(enters) == 1581, f"(got {len(enters)})")
    check("kercall names decoded (MSG_SENDV / MSG_RECEIVEV)",
          kercall_name(523) == "MSG_SENDV"
          and kercall_name(654) == "MSG_RECEIVEV")
    sample = next(e for e in kf.events if e.cls == 2 and e.ev == 654)
    check("kercall flags: ev654 is 64-bit EXIT of call 14",
          sample.kercall_is_exit and sample.kercall_is_64
          and sample.event_name == "MSG_RECEIVEV")
    check("thread states match sys/states.h (7=MQ_SEND, 12=NANOSLEEP)",
          THREAD_STATES[7] == "MQ_SEND" and THREAD_STATES[12] == "NANOSLEEP")

    table = process_table(kf)
    kinds = [e["kind"] for e in table["events"]]
    check("process events decoded (21 PROCCREATE_NAME + 94 PROCTHREAD_NAME)",
          kinds.count("PROCCREATE_NAME") == 21
          and kinds.count("PROCTHREAD_NAME") == 94,
          f"(got {len(kinds)} events)")
    check("process/thread names decoded (procnto, idle_cpu_0)",
          table["processes"].get(1) == "/proc/boot/procnto-smp-instr"
          and table["threads"].get((1, 1)) == "idle_cpu_0")

    model = build_model(kf)
    check("wait-for edges built (155)", len(model.edges) == 155,
          f"(got {len(model.edges)})")
    check("every edge's client resolved + rcvid tid cross-check 155/155",
          all(e.client for e in model.edges)
          and sum(e.rcvid_tid_verified for e in model.edges) == 155)
    closed = [e for e in model.edges if e.t_end is not None]
    check("edges close 115 REPLY + 39 MSG_ERROR, 1 open at EOF",
          len(closed) == 154
          and sum(e.end_kind == "REPLY" for e in closed) == 115
          and sum(e.end_kind == "ERROR" for e in closed) == 39,
          f"(closed={len(closed)})")
    check("server thread resolved for 155/155 edges",
          sum(e.server is not None for e in model.edges) == 155)
    check("3 of them via the backward window (exits at REC-2)",
          sum(e.server_backward for e in model.edges) == 3,
          f"(got {sum(e.server_backward for e in model.edges)})")
    check("1 unmatched closer (send predates capture)",
          model.unmatched_closers == 1, f"(got {model.unmatched_closers})")

    deadlocks = find_deadlocks(model.edges, model.cycles_per_sec,
                               model.trace_end_cycles, model.trace_end_index)
    inversions, stats = find_inversions(model.edges, model)
    check("healthy capture: no deadlocks, no inversions (detectors ran)",
          deadlocks == [] and inversions == [] and stats["examined"] == 155,
          f"(deadlocks={len(deadlocks)}, inversions={len(inversions)}, "
          f"examined={stats['examined']})")


def _ev(idx, cls, ev, cycles=0):
    from kevparse import Event
    return Event(index=idx, cpu=0, cls=cls, ev=ev, time_lo=0,
                 data0=0, data1=0, cycles=cycles)


class _FakeKf:
    def __init__(self, events):
        self.events = events


def test_aps_evaluation():
    from detect import evaluate_aps
    # No APS events at all -> measured negative, census evidence.
    r = evaluate_aps(_FakeKf([_ev(0, 5, 12), _ev(1, 5, 18),
                              _ev(2, 4, 1), _ev(3, 2, 100)]))
    check("aps: no APS events -> not_present (measured negative)",
          r["status"] == "not_present" and r["findings"] == []
          and r["aps_events_total"] == 0
          and r["system_events_total"] == 2
          and all(v == 0 for v in r["census"].values()),
          f"(status={r['status']}, sys={r['system_events_total']})")
    # Kernel bankruptcy events -> findings, one per event, wide bit too.
    r = evaluate_aps(_FakeKf([_ev(10, 5, 3), _ev(11, 5, 5, cycles=777),
                              _ev(12, 5, 5 | 0x200, cycles=888),
                              _ev(13, 5, 0x19)]))
    check("aps: APS_BNKR (incl. wide variant) -> anomaly_detected",
          r["status"] == "anomaly_detected"
          and len(r["findings"]) == 2
          and r["findings"][0]["event_index"] == 11
          and r["findings"][0]["cycles"] == 777
          and r["findings"][1]["event_index"] == 12
          and r["census"]["APS_BNKR"] == 2
          and r["census"]["APS_NAME"] == 1
          and r["census"]["APS_JOIN"] == 1,
          f"(status={r['status']}, findings={len(r['findings'])})")
    # Partitions active, no bankruptcy -> present, no findings claimed.
    r = evaluate_aps(_FakeKf([_ev(0, 5, 3), _ev(1, 5, 4),
                              _ev(2, 5, 0x1B)]))
    check("aps: APS activity w/o BNKR -> present_no_anomaly",
          r["status"] == "present_no_anomaly" and r["findings"] == []
          and r["aps_events_total"] == 3,
          f"(status={r['status']})")
    # Genuine capture: first.kev carries 1,641 SYSTEM events, 0 APS.
    kf = parse(TRACE)
    r = evaluate_aps(kf)
    check("aps: first.kev census — 0 APS among 1641 SYSTEM events",
          r["status"] == "not_present"
          and r["system_events_total"] == 1641
          and r["aps_events_total"] == 0,
          f"(sys={r['system_events_total']}, aps={r['aps_events_total']})")


def main():
    test_tarjan()
    test_deadlocks()
    test_deadlock_process_closure()
    test_inversions()
    test_aps_evaluation()
    test_real_trace()
    print()
    if failures:
        print(f"test-detect: {len(failures)} FAILURE(S): {failures}")
        return 1
    print("test-detect: ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
