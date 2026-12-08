#!/usr/bin/env python3
"""waitfor.py — wait-for graph construction for IPC Lens (design §3).

Builds the semantic IPC model from a parsed .kev capture:

  * per-thread state timeline (PR_TH thread-state events, with the
    priority/policy the kernel recorded at each transition),
  * process/thread names (PR_TH process events),
  * wait-for edges: a client thread blocked in SEND/REPLY on a server.

How an edge is recovered from the raw stream (all steps verified against
the SDP host traceprinter and by internal count closure on
traces/first.kev — see build-logs/ipc-lens-detect-7des.md):

  1. COMM SND_MESSAGE carries (rcvid, server_pid) but not the client.
     The client is the thread that enters SEND-/REPLY-blocked on the
     same CPU immediately after the SND_MESSAGE — MsgSend* blocks the
     caller synchronously, so the next such block on that CPU is the
     sender. Cross-check: the rcvid's tid field, (rcvid >> 16) & 0x3ff,
     equals client_tid - 1 (verified 155/155 on first.kev). The rcvid's
     pid field is NOT reliably decodable (only 52/155 match pid & 0x3fff),
     so it is never used for identity — only the tid cross-check is kept,
     as per-edge evidence (`rcvid_tid_verified`).
  2. COMM REC_MESSAGE (same rcvid, server_pid) identifies the server
     thread: the thread of that pid that leaves RECEIVE-blocked on the
     receiving CPU at/after the REC_MESSAGE — or, via the backward-
     window fallback in build_model, the latest such exit recorded
     just BEFORE the REC_MESSAGE (the dominant pattern in the genuine
     captures: exit at REC-2).
  3. COMM REPLY_MESSAGE and MSG_ERROR both carry (client_tid, client_pid)
     in (data0, data1) and close the client's oldest open edge. On
     first.kev: 155 SND_MESSAGEs close as 115 REPLY + 39 MSG_ERROR,
     1 left open at EOF; 1 REPLY_MESSAGE has no matching SND (its send
     predates the capture — the design §3 mid-session case).

Limitations, honestly: an edge's server thread can stay unresolved when
the server never leaves RECEIVE-blocked inside the capture window, or
never entered it (the message was already queued when MsgReceive ran);
such edges point at the server *process* node (pid, None) and are the
input to the deadlock detector's process-level closure. With the
backward-window fallback, first.kev resolves 155/155; the bench corpus
retains a few unresolved legs of exactly the never-blocked kind (most
prominently both legs of the class-B deadlock). Mutex/condvar waits
form no edge — the trace names no owner for them, so no owner is
invented.

Ordering vs clocks: the model is ordered by record index (the order the
tracelogger recorded, which is causal for every pairing above).
Reconstructed 64-bit cycle timestamps are per-CPU and can skew across
CPUs — on first.kev, 51/3.702 consecutive per-thread transition pairs
(1.4%) and 9/155 edge durations are non-monotonic in cycles. Detectors
therefore test overlap in index space and report cycle durations only
where they are consistent (see WaitForEdge.duration_reliable).
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

from kevparse import (  # noqa: E402
    THREAD_STATES,
    KevFile,
    logical_events,
    process_table,
)

STATE_SEND = 4
STATE_RECEIVE = 5
STATE_REPLY = 6
STATE_RUNNING = 1

COMM_SND_MESSAGE = 0
COMM_REC_MESSAGE = 2
COMM_REPLY_MESSAGE = 10
COMM_MSG_ERROR = 11

# Record-index window after a SND_MESSAGE in which the caller's block
# transition must appear (the block is part of the same kernel call, so
# it follows within a few records; 40 is a generous bound — on first.kev
# every one of the 155 sends pairs inside it).
BLOCK_WINDOW_RECORDS = 40

# Record-index window BEFORE a REC_MESSAGE in which pass 2 looks for
# the server thread's exit from RECEIVE-blocked (pass 2 step 2). The
# exit and the REC_MESSAGE are two records of the same kernel receive
# event, written into per-CPU buffers that are merged afterwards, so
# their relative order jitters by a few records. Measured on genuine
# captures: in the dominant pattern the exit sits 2 records before the
# REC_MESSAGE of the same receive. 64 is a generous bound; a backward
# candidate must additionally be unclaimed and lie after the edge's
# own SND_MESSAGE (see build_model).
REC_BACKWARD_WINDOW_RECORDS = 64


@dataclass
class Transition:
    index: int        # record index of the (first) member record
    cycles: int       # 64-bit timestamp
    cpu: int
    pid: int
    tid: int
    state: int        # STATE_* value
    priority: int = None
    policy: int = None

    @property
    def thread(self):
        return (self.pid, self.tid)

    @property
    def state_name(self) -> str:
        return THREAD_STATES.get(self.state, f"TH_{self.state}")


@dataclass
class WaitForEdge:
    client: tuple               # (pid, tid) of the blocked thread
    server_pid: int
    server: tuple = None        # (pid, tid) if resolved, else None
    kind: str = "REPLY"         # 'SEND' or 'REPLY' block kind
    rcvid: int = 0
    t_start: int = 0            # cycles
    t_end: int = None           # cycles; None = still blocked at EOF
    start_index: int = -1       # record index of the SND_MESSAGE
    end_index: int = None       # record index of REPLY_MESSAGE/MSG_ERROR
    end_kind: str = None        # 'REPLY' | 'ERROR' | None
    client_priority: int = None
    rcvid_tid_verified: bool = False
    # True when pass 2 resolved the server thread through the backward
    # window (receive-exit recorded just before the REC_MESSAGE).
    server_backward: bool = False

    @property
    def server_node(self):
        """Graph node for the server end (process-level if unresolved)."""
        return self.server if self.server is not None else (self.server_pid, None)

    @property
    def duration_reliable(self) -> bool:
        """False when the closing event's reconstructed timestamp precedes
        the opening one — cross-CPU clock skew in the per-CPU timestamp
        reconstruction (on first.kev: 9/155 edges, up to ~1.5M cycles).
        Ordering (record index) stays causal for those edges; only the
        cycle duration is unmeasurable."""
        return self.t_end is None or self.t_end >= self.t_start

    def duration_cycles(self, trace_end: int = 0):
        """Blocked duration in cycles, or None if not measurable."""
        if not self.duration_reliable:
            return None
        end = self.t_end if self.t_end is not None else trace_end
        return max(0, end - self.t_start)


@dataclass
class Model:
    transitions: list = field(default_factory=list)   # Transition, index order
    edges: list = field(default_factory=list)         # WaitForEdge
    proc_names: dict = field(default_factory=dict)    # pid -> name
    thread_names: dict = field(default_factory=dict)  # (pid, tid) -> name
    cycles_per_sec: int = 0
    trace_end_cycles: int = 0
    trace_end_index: int = 0
    comm_counts: dict = field(default_factory=dict)
    unmatched_closers: int = 0  # REPLY/ERROR with no open edge (mid-session)

    @classmethod
    def from_parts(cls, transitions, edges, proc_names=None, thread_names=None,
                   cycles_per_sec=0, trace_end_cycles=0, trace_end_index=0):
        """Build a Model directly from parts (unit tests, synthetic data)."""
        m = cls(transitions=list(transitions), edges=list(edges),
                proc_names=proc_names or {}, thread_names=thread_names or {},
                cycles_per_sec=cycles_per_sec,
                trace_end_cycles=trace_end_cycles,
                trace_end_index=trace_end_index)
        return m

    # -- timeline helpers -------------------------------------------------
    def transitions_of(self, thread):
        return [t for t in self.transitions if t.thread == thread]

    def threads(self):
        return sorted({t.thread for t in self.transitions})

    def running_intervals(self, thread):
        """Spans where the thread was RUNNING, as dicts with both record
        -index and cycle bounds: {"index_start", "index_end", "cycles_start",
        "cycles_end", "priority"}. A span runs from the transition into
        RUNNING until the thread's next transition (or trace end).
        Priority is the one the kernel recorded at that transition
        (may be None). Index bounds are the causal ordering; cycle bounds
        can be locally skewed across CPUs (see WaitForEdge.duration_reliable).
        """
        out = []
        trans = self.transitions_of(thread)
        for i, t in enumerate(trans):
            if t.state != STATE_RUNNING:
                continue
            nxt = trans[i + 1] if i + 1 < len(trans) else None
            out.append({
                "index_start": t.index,
                "index_end": nxt.index if nxt else self.trace_end_index + 1,
                "cycles_start": t.cycles,
                "cycles_end": nxt.cycles if nxt else self.trace_end_cycles,
                "priority": t.priority,
            })
        return out

    def last_priority_before(self, thread, index):
        """Most recent priority recorded for the thread at/before the
        transition with the given record index (index = causal order)."""
        prio = None
        for t in self.transitions_of(thread):
            if t.index > index:
                break
            if t.priority is not None:
                prio = t.priority
        return prio

    def name_of(self, thread):
        if thread in self.thread_names:
            return self.thread_names[thread]
        return self.proc_names.get(thread[0])


def _build_transitions(kf: KevFile) -> list:
    out = []
    for lev in logical_events(kf):
        if lev.cls != 4 or lev.ev >= 64:
            continue
        pid, tid, prio, policy = lev.thread_state()
        out.append(Transition(index=lev.index, cycles=lev.cycles, cpu=lev.cpu,
                              pid=pid, tid=tid, state=lev.ev,
                              priority=prio, policy=policy))
    out.sort(key=lambda t: t.index)
    return out


def build_model(kf: KevFile) -> Model:
    """Correlate COMM + PR_TH events of a parsed capture into a Model."""
    transitions = _build_transitions(kf)
    table = process_table(kf)
    model = Model(
        transitions=transitions,
        proc_names=table["processes"],
        thread_names=table["threads"],
        cycles_per_sec=kf.header.cycles_per_sec,
        trace_end_cycles=max((e.cycles for e in kf.events), default=0),
        trace_end_index=max((e.index for e in kf.events), default=0),
    )
    by_thread = {}
    for t in transitions:
        by_thread.setdefault(t.thread, []).append(t)
    blocks = [t for t in transitions if t.state in (STATE_SEND, STATE_REPLY)]
    comm = [e for e in kf.events if e.cls == 7]
    for e in comm:
        model.comm_counts[e.event_name] = \
            model.comm_counts.get(e.event_name, 0) + 1

    edges = []
    claimed_blocks = set()
    open_edges = []

    # Pass 1: SND_MESSAGE -> client block -> open edge.
    for e in comm:
        if e.ev != COMM_SND_MESSAGE:
            continue
        client_block = None
        for b in blocks:
            if b.index <= e.index or b.index in claimed_blocks:
                continue
            if b.index > e.index + BLOCK_WINDOW_RECORDS:
                break
            if b.cpu == e.cpu:
                client_block = b
                break
        if client_block is None:
            continue  # send whose block fell outside the window/capture
        claimed_blocks.add(client_block.index)
        edge = WaitForEdge(
            client=client_block.thread,
            server_pid=e.data1,
            kind="SEND" if client_block.state == STATE_SEND else "REPLY",
            rcvid=e.data0,
            t_start=e.cycles,
            start_index=e.index,
            client_priority=client_block.priority,
            rcvid_tid_verified=((e.data0 >> 16) & 0x3FF) == client_block.tid - 1,
        )
        edges.append(edge)
        open_edges.append(edge)

    # Pass 2: REC_MESSAGE -> resolve the server thread of an open edge.
    #
    # Primary rule (unchanged from the detector stage): the first
    # transition of the server process at/after the REC_MESSAGE, on the
    # receiving CPU, whose previous state is RECEIVE-blocked.
    #
    # Backward-window fallback (bench fix, 7 Des): when the forward
    # scan finds nothing, look BACKWARD in
    # [REC - REC_BACKWARD_WINDOW_RECORDS, REC) for the latest
    # receive-exit on the REC's CPU that lies after the edge's own
    # SND_MESSAGE. Rationale, measured on the genuine captures: in the
    # dominant pattern the exit of a receive is recorded 2 records
    # BEFORE the REC_MESSAGE of the same receive (per-CPU buffer merge
    # order), and the forward scan pairs such a leg only by consuming
    # the NEXT episode's exit — which fails outright when no later
    # episode exists. On first.kev exactly 3 edges were stuck this way
    # (starts 16609, 18764, 18918; their exits sit at REC-2 and are
    # named by the fallback). The fallback is strictly additive: it
    # fires only where the forward scan found nothing, never overrides
    # a forward resolution, and an exit it names may already have been
    # named by an earlier edge's forward scan — in every measured case
    # both name the same thread (the exit belongs to this leg's
    # receive; the earlier edge merely reached it first).
    #
    # Legs whose receiver never entered RECEIVE-blocked at all (the
    # message was already queued when MsgReceive ran — e.g. edge A->B
    # of the bench deadlock, whose server process has zero THRECEIVE
    # events in the whole capture, traceprinter-verified) have no
    # receive-exit anywhere; they stay unresolved here and are covered
    # by the deadlock detector's process-level closure (§4.1).
    #
    # Stronger pairing disciplines (claims-aware claiming, entry-
    # conditioned forward scans, ordinal REC<->edge pairing) were
    # implemented and measured against the full corpus on 7 Des and
    # all regressed it — the REC stream and the exit stream are not
    # in 1:1 episode correspondence (never-blocked receives emit a
    # REC but no exit), so any discipline that lets one REC's failure
    # shift the pairing of the next loses more edges than it saves.
    # See build-logs/ipc-lens-benchfix-7des.md.
    by_pid = {}
    for t in transitions:
        by_pid.setdefault(t.pid, []).append(t)
    prev_map = {}
    for lst in by_thread.values():
        for i, t in enumerate(lst):
            prev_map[t.index] = lst[i - 1] if i else None

    for e in comm:
        if e.ev != COMM_REC_MESSAGE:
            continue
        edge = next((c for c in open_edges
                     if c.rcvid == e.data0 and c.server is None
                     and c.start_index < e.index), None)
        if edge is None:
            continue
        for t in transitions:
            if t.index < e.index or t.pid != e.data1 or t.cpu != e.cpu:
                continue
            if t.state == STATE_RECEIVE:
                continue
            prev = [p for p in by_thread.get(t.thread, [])
                    if p.index < t.index]
            if prev and prev[-1].state == STATE_RECEIVE:
                edge.server = t.thread
                break
        if edge.server is not None:
            continue
        lo = e.index - REC_BACKWARD_WINDOW_RECORDS
        best = None
        for t in by_pid.get(e.data1, ()):
            if t.index < lo or t.index >= e.index or t.cpu != e.cpu:
                continue
            if t.state == STATE_RECEIVE or t.index <= edge.start_index:
                continue
            p = prev_map.get(t.index)
            if p is not None and p.state == STATE_RECEIVE:
                best = t  # latest wins: scan is in index order
        if best is not None:
            edge.server = best.thread
            edge.server_backward = True

    # Pass 3: REPLY_MESSAGE / MSG_ERROR (both carry client tid, pid) close
    # the client's oldest open edge.
    for e in comm:
        if e.ev not in (COMM_REPLY_MESSAGE, COMM_MSG_ERROR):
            continue
        client = (e.data1, e.data0)
        edge = next((c for c in open_edges
                     if c.client == client and c.t_end is None
                     and c.start_index < e.index), None)
        if edge is None:
            model.unmatched_closers += 1
            continue
        edge.t_end = e.cycles
        edge.end_index = e.index
        edge.end_kind = "REPLY" if e.ev == COMM_REPLY_MESSAGE else "ERROR"

    # Refine kind: an edge claimed at a SEND block that later REPLY-blocks
    # (same send, server picked the message up) is a REPLY wait.
    for edge in edges:
        end = edge.end_index if edge.end_index is not None else 1 << 62
        states = [t.state for t in by_thread.get(edge.client, [])
                  if edge.start_index < t.index < end]
        if STATE_REPLY in states:
            edge.kind = "REPLY"
        elif STATE_SEND in states:
            edge.kind = "SEND"

    model.edges = edges
    return model
