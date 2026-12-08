#!/usr/bin/env python3
"""Swimlane tests for IPC Lens — host-side, no QNX SDP/license/API key.

Layers:
  1. Integration over the committed genuine captures: first.kev (healthy
     reference) and traces/bench/deadlock.kev (class-B ground truth).
     The swimlane must be a faithful projection of the wait-for model:
     one arrow per edge, contiguous per-thread state segments, and —
     with --focus — the deadlock participants floated to the top lanes.
  2. Unit tests over a hand-built Model (Model.from_parts): exact
     segment boundaries and clock-skew honesty on arrow durations.

Synthetic data is used ONLY at the model level — never as fake .kev
trace evidence (project rule).

Run via:  make test-host
"""

import os
import sys

BASE = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(BASE, "tools"))
sys.path.insert(0, os.path.join(BASE, "src"))

import kevparse  # noqa: E402
import swimlane  # noqa: E402
from waitfor import Model, Transition, WaitForEdge, build_model  # noqa: E402

FIRST = os.path.join(BASE, "traces", "first.kev")
DEADLOCK = os.path.join(BASE, "traces", "bench", "deadlock.kev")

failures = []


def check(name, cond, detail=""):
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}")
    if not cond:
        failures.append(name)


# ---------------------------------------------------------------------------
# 1. Integration — first.kev
# ---------------------------------------------------------------------------
def test_first():
    kf = kevparse.parse(FIRST)
    model = build_model(kf)
    sw = swimlane.build_swimlane(model)

    check("swimlane first: one arrow per model edge",
          len(sw["arrows"]) == len(model.edges) == 155,
          f"arrows={len(sw['arrows'])} edges={len(model.edges)}")
    check("swimlane first: thread census matches model",
          sw["threads_total"] == len(model.threads()),
          f"threads={sw['threads_total']}")
    edge_keys = sorted((e.client, e.server_node, e.start_index)
                       for e in model.edges)
    arrow_keys = sorted((a["client"], a["target"], a["start_index"])
                        for a in sw["arrows"])
    check("swimlane first: arrows mirror edges exactly",
          arrow_keys == edge_keys)

    contiguous = True
    for lane in sw["lanes"]:
        if lane["process_level"]:
            continue
        segs = lane["segments"]
        trans = model.transitions_of(lane["node"])
        if not segs or segs[0]["index_start"] != trans[0].index:
            contiguous = False
        if segs[-1]["index_end"] != model.trace_end_index + 1:
            contiguous = False
        for a, b in zip(segs, segs[1:]):
            if a["index_end"] != b["index_start"]:
                contiguous = False
    check("swimlane first: lane segments contiguous, span to trace end",
          contiguous)
    # With every lane kept, the IPC block states this capture actually
    # contains must appear as segments. Measured census of first.kev
    # transitions: RECEIVE 323, REPLY 156, SEND 0 — every MsgSend caller
    # went straight to REPLY-blocked because its server was already
    # waiting in RECEIVE (the same never-blocked pattern the bench-fix
    # log documents). SEND segments are asserted on deadlock.kev below,
    # where the state does occur.
    sw_all = swimlane.build_swimlane(model, max_lanes=100000)
    states_seen = {s["state_name"] for l in sw_all["lanes"]
                   for s in l["segments"]}
    check("swimlane first: RECEIVE/REPLY segments present (SEND "
          "measured absent in this capture)",
          {"RECEIVE", "REPLY"} <= states_seen and "SEND" not in states_seen,
          f"states={sorted(states_seen)}")

    sw8 = swimlane.build_swimlane(model, max_lanes=8)
    thread_lanes = [l for l in sw8["lanes"] if not l["process_level"]]
    check("swimlane first: max-lanes truncation is honest",
          len(thread_lanes) == 8
          and sw8["lanes_omitted"] == sw["threads_total"] - 8,
          f"omitted={sw8['lanes_omitted']}")

    text = swimlane.render_text(sw, "first.kev", model.cycles_per_sec)
    check("swimlane first: text render carries header + arrow count",
          "IPC Lens swimlane" in text and "arrows 155" in text)
    page = swimlane.render_html(sw, "first.kev", model.cycles_per_sec)
    n_segments = sum(len(l["segments"]) for l in sw["lanes"])
    check("swimlane first: HTML render is a static SVG page, one rect "
          "per segment",
          "<svg" in page and page.count("<rect") == n_segments
          and "PROCESS" in page,
          f"rects={page.count('<rect')} segments={n_segments}")


# ---------------------------------------------------------------------------
# 2. Integration — deadlock.kev with focus
# ---------------------------------------------------------------------------
def test_deadlock_focus():
    kf = kevparse.parse(DEADLOCK)
    model = build_model(kf)
    focus = swimlane.focus_threads_for(kf)
    sw = swimlane.build_swimlane(model, focus_threads=focus)

    top2 = {l["node"] for l in sw["lanes"][:2]}
    check("swimlane deadlock: focus floats both deadlock threads to top",
          top2 == {(1249304, 1), (1249305, 1)}, f"top2={top2}")
    proc_lanes = {l["node"] for l in sw["lanes"] if l["process_level"]}
    check("swimlane deadlock: process pseudo-lanes exist for "
          "unresolved legs",
          (1249304, None) in proc_lanes or (1249305, None) in proc_lanes,
          f"proc_lanes={sorted(proc_lanes)}")
    check("swimlane deadlock: at least one arrow targets a process node",
          any(a["target"][1] is None for a in sw["arrows"]))
    b_lane = [l for l in sw["lanes"] if l["node"] == (1249305, 1)][0]
    check("swimlane deadlock: SEND-blocked segments render on the "
          "deadlocked sender's lane",
          any(s["state_name"] == "SEND" for s in b_lane["segments"]))


# ---------------------------------------------------------------------------
# 3. Unit — synthetic model
# ---------------------------------------------------------------------------
def test_unit():
    trans = [
        Transition(index=10, cycles=1000, cpu=0, pid=7, tid=1, state=1),
        Transition(index=20, cycles=2000, cpu=0, pid=7, tid=1, state=6),
        Transition(index=30, cycles=3000, cpu=0, pid=7, tid=1, state=2),
    ]
    edge = WaitForEdge(client=(7, 1), server_pid=9, server=(9, 2),
                       kind="REPLY", rcvid=5, t_start=2000, t_end=3000,
                       start_index=20, end_index=30)
    skewed = WaitForEdge(client=(7, 1), server_pid=9, server=None,
                         kind="SEND", rcvid=6, t_start=3000, t_end=2500,
                         start_index=30, end_index=40)
    model = Model.from_parts(trans, [edge, skewed],
                             proc_names={7: "client", 9: "server"},
                             cycles_per_sec=1000, trace_end_cycles=4000,
                             trace_end_index=50)
    sw = swimlane.build_swimlane(model)
    lane = [l for l in sw["lanes"] if l["node"] == (7, 1)][0]
    bounds = [(s["index_start"], s["index_end"], s["state_name"])
              for s in lane["segments"]]
    check("swimlane unit: segment boundaries exact",
          bounds == [(10, 20, "RUNNING"), (20, 30, "REPLY"),
                     (30, 51, "READY")], f"bounds={bounds}")
    by_rcvid = {a["rcvid"]: a for a in sw["arrows"]}
    check("swimlane unit: arrow duration from cycles when reliable",
          by_rcvid[5]["duration_cycles"] == 1000)
    check("swimlane unit: skewed arrow duration is None, never invented",
          by_rcvid[6]["duration_cycles"] is None
          and by_rcvid[6]["target"] == (9, None))


def main():
    test_first()
    test_deadlock_focus()
    test_unit()
    print(f"\n{('ALL PASS' if not failures else 'FAILURES: ' + str(failures))}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
