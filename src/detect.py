#!/usr/bin/env python3
"""detect.py — deterministic detectors over the IPC wait-for model.

Implements IPC Lens design §4:

  §4.1 Deadlock: Tarjan SCC over the *time-overlapping* wait-for graph.
       A cycle is reported only if its member edges are simultaneously
       active (the design's transient filter): a sweep over edge
       intervals runs Tarjan at every edge start, and each distinct
       cycle is reported once with its true overlap window
       [max(start), min(end)].
       Process-level closure (§4.1 amendment, bench class B): the
       closing leg of a pure synchronous-IPC deadlock can be
       structurally unresolvable at thread level — the destination
       process never receives again (that IS the deadlock), or never
       entered RECEIVE-blocked because the message was already queued,
       so no server thread exists in the trace. The detector therefore
       also closes the graph at process granularity: a process node
       (pid, None) links to every blocked client thread of that process
       when EVERY thread of the process observed in the capture is
       itself blocked as a client at that moment (the process cannot
       service the pending receive with any thread it has). A cycle
       that needs such a link is reported with level "process" — the
       cycle is proven between processes, and the report says so;
       it is never dressed up as a thread-level cycle.
  §4.2 Priority inversion: a high-priority client H blocked on a server
       S while (a) S is never observed RUNNING at a priority >= H's
       (priority inheritance absent or ineffective) and (b) medium
       threads M (S_base < M < H) actually run inside the window.
       `fixed_priority_suspect` flags exactly the pattern that
       _NTO_CHF_FIXED_PRIORITY produces — with an explicit caveat: the
       channel's creation flags are not carried in the trace stream,
       so this detector cannot distinguish that flag from any other
       cause of missing inheritance. It reports the observable, not
       the unobservable.
  §4.3 APS anomalies: measured evaluation (supersedes the v1
       design-level stub). The APS event family of the SYSTEM class
       (sys/trace.h _NTO_TRACE_SYS_APS_*) is censused in the raw
       stream; the verdict is derived from the counts. A kernel
       APS_BNKR event is an aps_anomaly finding. No APS events at
       all is a measured negative ("not_present"), not a skip: on
       SDP 8.0 the traced target emits none because the SDP ships
       no APS programming interface or utility with which partitions
       could be configured (verified: no sched_aps.h, no aps
       utility, no APS guide in the SDP). Per-partition budget
       percentages are NOT decoded — SDP 8.0 publishes no payload
       layout for the APS trace events (sys/traceparser.h carries
       none), so the detector reports counts, never invented fields.

Everything is a pure function of the model — no I/O, no randomness —
so findings are reproducible byte-for-byte from the same capture.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from waitfor import STATE_RUNNING, Model  # noqa: E402


# --------------------------------------------------------------------------
# Tarjan SCC (iterative; recursion limits do not apply to trace-sized graphs)
# --------------------------------------------------------------------------
def tarjan_scc(nodes, adj):
    """Strongly connected components of a directed graph.

    nodes: iterable of nodes. adj: dict node -> iterable of successors.
    Returns a list of components, each a list of nodes.
    """
    index_counter = [0]
    index = {}
    lowlink = {}
    stack = []
    on_stack = set()
    result = []

    for root in nodes:
        if root in index:
            continue
        work = [(root, iter(adj.get(root, ())))]
        index[root] = lowlink[root] = index_counter[0]
        index_counter[0] += 1
        stack.append(root)
        on_stack.add(root)
        while work:
            node, it = work[-1]
            descended = False
            for succ in it:
                if succ not in index:
                    index[succ] = lowlink[succ] = index_counter[0]
                    index_counter[0] += 1
                    stack.append(succ)
                    on_stack.add(succ)
                    work.append((succ, iter(adj.get(succ, ()))))
                    descended = True
                    break
                elif succ in on_stack:
                    lowlink[node] = min(lowlink[node], index[succ])
            if descended:
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                lowlink[parent] = min(lowlink[parent], lowlink[node])
            if lowlink[node] == index[node]:
                comp = []
                while True:
                    w = stack.pop()
                    on_stack.discard(w)
                    comp.append(w)
                    if w == node:
                        break
                result.append(comp)
    return result


def _cycle_path(comp, adj):
    """Extract one concrete cycle (list of nodes) inside a component."""
    comp_set = set(comp)
    start = comp[0]
    # DFS from start until we return to it, staying inside the component.
    path = [start]
    visited = {start}
    stack = [(start, iter(adj.get(start, ())))]
    while stack:
        node, it = stack[-1]
        advanced = False
        for succ in it:
            if succ == start and len(path) > 1:
                return path
            if succ in comp_set and succ not in visited:
                visited.add(succ)
                path.append(succ)
                stack.append((succ, iter(adj.get(succ, ()))))
                advanced = True
                break
        if not advanced:
            stack.pop()
            path.pop()
    return path  # component order fallback (should not happen for SCC>1)


# --------------------------------------------------------------------------
# §4.1 Deadlock
# --------------------------------------------------------------------------
def find_deadlocks(edges, cycles_per_sec=0, trace_end_cycles=0,
                   trace_end_index=0, known_threads=None):
    """Detect wait cycles among simultaneously-active wait-for edges.

    edges: list of WaitForEdge. An edge is active on the record-index
    interval [start_index, end_index) (end_index None = active until
    trace end): two edges overlap iff they were open at the same point
    of the recorded stream. Cycle durations are reported in cycles only
    when every member edge's timestamps are mutually consistent
    (cross-CPU clock skew otherwise — see waitfor.py).

    known_threads: optional set of every (pid, tid) observed in the
    capture (Model.threads()); used only by the process-level closure
    to decide whether a process has any thread free to receive. When
    omitted, the thread set is approximated from the edges themselves
    (clients + resolved servers).
    Returns a list of finding dicts (JSON-friendly). Each finding
    carries "level": "thread" for a cycle closed entirely between
    resolved threads, or "process" when closure at process granularity
    was needed (see module docstring).
    """
    INF = float("inf")
    points = []  # (index, order, edge) — ends (order 0) before starts (1)
    for e in edges:
        points.append((e.start_index, 1, e))
        points.append((e.end_index if e.end_index is not None else INF, 0, e))
    points.sort(key=lambda p: (p[0], p[1]))

    if known_threads is None:
        known_threads = set()
        for e in edges:
            known_threads.add(e.client)
            if e.server is not None:
                known_threads.add(e.server)
    known_by_pid = {}
    for th in known_threads:
        known_by_pid.setdefault(th[0], set()).add(th)

    active = {}  # (client, server_node) -> edge
    seen = {}    # frozenset(edge keys) -> finding

    def current_cycles():
        nodes = list({n for e in active.values()
                      for n in (e.client, e.server_node)})
        adj = {}
        for e in active.values():
            adj.setdefault(e.client, []).append(e.server_node)
        # Process-level closure: an unresolved edge waits on process
        # node (pid, None). If every thread of that process observed in
        # the capture is itself blocked as a client right now, the
        # process cannot service the pending receive — link the
        # process node to those blocked threads so a cycle that exists
        # between processes can close (and be labelled as such).
        blocked = {e.client for e in active.values()}
        for e in active.values():
            if e.server is not None:
                continue
            pnode = e.server_node
            threads_p = known_by_pid.get(e.server_pid, set())
            if threads_p and threads_p <= blocked:
                for c in sorted(threads_p):
                    adj.setdefault(pnode, []).append(c)
        cycles = []
        for comp in tarjan_scc(nodes, adj):
            if len(comp) > 1:
                cycles.append((comp, adj))
            elif comp and any(e.client == comp[0]
                               and e.server_node == comp[0]
                               for e in active.values()):
                cycles.append((comp, adj))  # self-loop
        return cycles

    for _at, order, edge in points:
        key = (edge.client, edge.server_node)
        if order == 0:
            active.pop(key, None)
            continue
        active[key] = edge
        for comp, adj in current_cycles():
            members = [e for e in active.values()
                       if e.client in comp and e.server_node in comp]
            fkey = frozenset((e.client, e.server_node) for e in members)
            if fkey in seen:
                continue
            cyc_start = max(e.t_start for e in members)
            cyc_end = min(e.t_end if e.t_end is not None
                          else trace_end_cycles for e in members)
            overlap_cycles = cyc_end - cyc_start
            reliable = overlap_cycles >= 0 and all(
                e.duration_reliable for e in members)
            path = _cycle_path(comp, adj)
            level = "process" if (
                any(e.server is None for e in members)
                or any(n[1] is None for n in path)) else "thread"
            seen[fkey] = {
                "type": "deadlock",
                "level": level,
                "threads": [list(n) for n in path],
                "edges": [
                    {"client": list(e.client),
                     "server": list(e.server_node),
                     "server_resolved": e.server is not None,
                     "kind": e.kind,
                     "start_index": e.start_index}
                    for e in members
                ],
                "overlap_records": int(min(
                    e.end_index if e.end_index is not None
                    else trace_end_index + 1 for e in members)
                    - max(e.start_index for e in members)),
                "overlap_cycles": int(overlap_cycles) if reliable else None,
                "overlap_seconds": (round(overlap_cycles / cycles_per_sec, 6)
                                    if reliable and cycles_per_sec else None),
                "clock_skew": not reliable,
                "unresolved_at_eof": any(e.t_end is None for e in members),
                "note": (
                    "Cycle closed at process level: at least one leg's "
                    "server thread is not identifiable from the trace "
                    "(the destination process never received the "
                    "message, or never entered RECEIVE-blocked because "
                    "the message was already queued), and every thread "
                    "of that process observed in the capture was itself "
                    "blocked at the time. The cycle is proven between "
                    "processes; member threads are shown where the "
                    "trace resolves them."
                    if level == "process" else
                    "Cycle closed entirely between resolved threads."),
            }
    return list(seen.values())


# --------------------------------------------------------------------------
# §4.2 Priority inversion
# --------------------------------------------------------------------------
def find_inversions(edges, model: Model, min_block_records=0):
    """Detect unbounded priority inversions (design §4.2).

    The examination window is the edge's record-index interval (causal
    order); cycle durations are reported only when the edge's own
    timestamps are consistent. Returns (findings, stats). An edge is
    examined only when its server thread and the client's priority are
    both known; the rest are counted in stats, never silently dropped.
    """
    findings = []
    stats = {"examined": 0, "skipped_no_server_thread": 0,
             "skipped_no_client_priority": 0, "skipped_too_short": 0}
    for e in edges:
        if e.server is None:
            stats["skipped_no_server_thread"] += 1
            continue
        if e.client_priority is None:
            stats["skipped_no_client_priority"] += 1
            continue
        stats["examined"] += 1
        i0 = e.start_index
        i1 = e.end_index if e.end_index is not None \
            else model.trace_end_index + 1
        if i1 - i0 < min_block_records:
            stats["skipped_too_short"] += 1
            continue
        p_high = e.client_priority
        server = e.server
        base = model.last_priority_before(server, i0)
        if base is None:
            base = next((t.priority for t in model.transitions_of(server)
                         if t.index >= i0 and t.priority is not None), None)
        server_runs = [iv for iv in model.running_intervals(server)
                       if iv["index_end"] > i0 and iv["index_start"] < i1
                       and iv["priority"] is not None]
        inheritance_observed = any(iv["priority"] >= p_high
                                   for iv in server_runs)
        if inheritance_observed:
            continue
        mediums = []
        for thread in model.threads():
            if thread in (e.client, server):
                continue
            ran = 0
            p_med = None
            for iv in model.running_intervals(thread):
                if iv["index_end"] <= i0 or iv["index_start"] >= i1 \
                        or iv["priority"] is None:
                    continue
                ran += min(iv["index_end"], i1) - max(iv["index_start"], i0)
                p = iv["priority"]
                p_med = p if p_med is None else max(p_med, p)
            if ran > 0 and base is not None and p_med is not None \
                    and base < p_med < p_high:
                mediums.append({"thread": list(thread), "priority": p_med,
                                "running_records": ran})
        if not mediums:
            continue
        duration = e.duration_cycles(model.trace_end_cycles)
        findings.append({
            "type": "priority_inversion",
            "client": list(e.client),
            "server": list(server),
            "mediums": mediums,
            "client_priority": p_high,
            "server_base_priority": base,
            "server_max_priority_running": max(
                (iv["priority"] for iv in server_runs), default=None),
            "inheritance_observed": False,
            "window_records": i1 - i0,
            "window_cycles": duration,
            "window_seconds": (round(duration / model.cycles_per_sec, 6)
                               if duration is not None
                               and model.cycles_per_sec else None),
            "clock_skew": duration is None,
            "start_index": e.start_index,
            "end_index": e.end_index,
            "fixed_priority_suspect": True,
            "note": ("Server never ran at the client's priority while the "
                     "client waited, and medium-priority work preempted it "
                     "— the observable signature of disabled priority "
                     "inheritance (e.g. _NTO_CHF_FIXED_PRIORITY). Channel "
                     "creation flags are not carried in the trace stream, "
                     "so the flag itself cannot be confirmed from the "
                     "trace alone."),
        })
    return findings, stats


# --------------------------------------------------------------------------
# §4.3 APS evaluation (measured; supersedes the v1 design-level stub)
# --------------------------------------------------------------------------
# The verdict is a pure function of the SYSTEM-class census:
#   APS_BNKR present  -> "anomaly_detected": one finding per event.
#                        The bankruptcy was detected by the kernel's
#                        own APS scheduler; the detector only has to
#                        read it out of the stream.
#   other APS events  -> "present_no_anomaly": partitions were
#                        active in the window and no bankruptcy was
#                        recorded. Budget percentages are reported
#                        as event counts, not decoded values (no
#                        published payload layout — see module doc).
#   no APS events     -> "not_present": a measured negative. The
#                        census numbers are the evidence.
APS_EVENT_IDS = {
    3: "APS_NAME", 4: "APS_BUDGETS", 5: "APS_BNKR",
    0x16: "APS_PSTATS", 0x17: "APS_OSTATS", 0x18: "APS_INFO",
    0x19: "APS_JOIN", 0x1A: "APS_THREAD", 0x1B: "APS_PROCESS",
}
_APS_BNKR = 5
_WIDE_BIT = 0x200  # wide/64 variant flag inside the event field


def evaluate_aps(kf) -> dict:
    census = {name: 0 for name in APS_EVENT_IDS.values()}
    system_total = 0
    findings = []
    for e in kf.events:
        if e.cls != 5:
            continue
        system_total += 1
        base = e.ev & ~_WIDE_BIT
        name = APS_EVENT_IDS.get(base)
        if name is None:
            continue
        census[name] += 1
        if base == _APS_BNKR:
            findings.append({
                "type": "aps_bankruptcy",
                "event_index": e.index,
                "cycles": e.cycles,
                "cpu": e.cpu,
            })
    aps_total = sum(census.values())
    if findings:
        status = "anomaly_detected"
        reason = (f"The kernel APS scheduler emitted {len(findings)} "
                  f"APS_BNKR (partition bankruptcy) event(s) in this "
                  f"capture; each is reported as a finding with its "
                  f"record index and kernel cycle timestamp.")
    elif aps_total:
        status = "present_no_anomaly"
        reason = (f"{aps_total} APS event(s) in this capture show "
                  f"partitions were active, and no APS_BNKR "
                  f"(bankruptcy) event was recorded. Per-partition "
                  f"budget percentages are not decoded: SDP 8.0 "
                  f"publishes no payload layout for APS trace events, "
                  f"so counts are reported, not invented fields.")
    else:
        status = "not_present"
        reason = (f"Measured negative: 0 APS events among "
                  f"{system_total} SYSTEM-class events in this "
                  f"capture — the traced system ran no APS activity. "
                  f"On SDP 8.0 that is the only reachable state: the "
                  f"SDP ships no APS programming interface or utility "
                  f"(no sched_aps.h, no aps utility, no APS guide), "
                  f"so partitions cannot be configured on this "
                  f"target. This is a census result, not an "
                  f"unevaluated skip.")
    return {
        "type": "aps_anomalies",
        "status": status,
        "reason": reason,
        "census": census,
        "system_events_total": system_total,
        "aps_events_total": aps_total,
        "findings": findings,
    }


def analyze(kf) -> dict:
    """Run the full detector suite over a parsed capture (kevparse KevFile)."""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
    from waitfor import build_model  # local import: path set above

    model = build_model(kf)
    deadlocks = find_deadlocks(model.edges, model.cycles_per_sec,
                               model.trace_end_cycles, model.trace_end_index,
                               known_threads=set(model.threads()))
    inversions, inv_stats = find_inversions(model.edges, model)
    for f in deadlocks:
        f["thread_names"] = [model.name_of(tuple(t)) for t in f["threads"]]
    for f in inversions:
        for key in ("client", "server"):
            name = model.name_of(tuple(f[key]))
            if name:
                f[key + "_name"] = name
        for m in f["mediums"]:
            name = model.name_of(tuple(m["thread"]))
            if name:
                m["name"] = name
    return {
        "edges": len(model.edges),
        "edges_closed": sum(1 for e in model.edges if e.t_end is not None),
        "edges_server_resolved": sum(1 for e in model.edges
                                     if e.server is not None),
        "edges_server_resolved_backward": sum(
            1 for e in model.edges if e.server_backward),
        "unmatched_closers": model.unmatched_closers,
        "deadlocks": deadlocks,
        "inversions": inversions,
        "inversion_stats": inv_stats,
        "aps": evaluate_aps(kf),
    }
