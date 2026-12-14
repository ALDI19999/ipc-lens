#!/usr/bin/env python3
"""kevparse.py — parser for genuine QNX 8.0 tracelogger `.kev` files.

Part of IPC Lens (QNX Global Hackathon, Developer Tooling & Host Tools).

The `.kev` layout implemented here follows the format published by QNX in
SDP 8.0 (`sys/trace.h`, `sys/traceparser.h`, `sys/states.h`) and was verified
byte-by-byte against a genuine tracelogger capture from a real QNX 8.0.0
target (see traces/first.kev and `make test-host`):

  1. ASCII header:  "TRACE_HEADER_BEGIN::" KEY "::" VALUE ... "TRACE_HEADER_END::"
  2. Binary syspage blob, exactly TRACE_SYSPAGE_LEN bytes.
  3. Fixed 16-byte event records:
        u32 header | u32 time (low 32 bits of the CPU cycle counter) | u32 data[2]
     Header bit fields (sys/trace.h):
        event = header & 0x3ff          (10 bits)
        class = (header >> 10) & 0x1f   (5 bits)
        cpu   = (header >> 24) & 0x3f   (6 bits)
  4. Full 64-bit timestamps are reconstructed per CPU: CONTROL:TIME events
     carry the current high bits (msb) of the cycle counter.

Validation invariant: the sum of `num_events` over all CONTROL:BUFFER
records must equal the number of records walked, and the walk must end
exactly at EOF. `summary()` reports both checks.

Files that do not start with the genuine tracelogger header are rejected.
(In particular, a file starting with an invented magic such as "QNXKEV80"
is NOT a tracelogger capture and will not be parsed.)
"""

from __future__ import annotations

import json
import struct
import sys
from collections import Counter
from dataclasses import dataclass, field

HEADER_BEGIN = b"TRACE_HEADER_BEGIN::"
HEADER_END = b"TRACE_HEADER_END::"
RECORD = struct.Struct("<IIII")  # header, time_lo, data0, data1
RECORD_SIZE = 16

# Class numbers as stored in the .kev stream. Anchored empirically against
# traceprinter output for CONTROL and COMM (exact count match, 8/8 COMM
# event names), and against sys/trace.h / sys/states.h for THREAD states.
CLASS_NAMES = {
    0: "EMPTY",
    1: "CONTROL",
    2: "KERCALL",
    3: "INT",
    4: "THREAD",
    5: "SYSTEM",
    6: "USER",   # _TRACE_USER_C in sys/trace.h: TraceEvent() user events
                 # (e.g. /dev/ipcctl markers, design §8.2)
    7: "COMM",
}

CONTROL_EVENTS = {1: "TIME", 2: "BUFFER", 4: "BUFFER_END"}

# SYSTEM class events (sys/trace.h _NTO_TRACE_SYS_*). Wide variants set
# bit 0x200 in the event field (e.g. SYS_IPI|0x200 = 528); event_name
# masks that bit before lookup. The APS family (3, 4, 5, 0x16..0x1b)
# is what the APS evaluation in src/detect.py censuses.
SYSTEM_EVENTS = {
    1: "SYS_RESERVED", 2: "SYS_PATHMGR", 3: "SYS_APS_NAME",
    4: "SYS_APS_BUDGETS", 5: "SYS_APS_BNKR", 6: "SYS_MMAP",
    7: "SYS_MUNMAP", 8: "SYS_MAPNAME", 9: "SYS_ADDRESS",
    10: "SYS_FUNC_ENTER", 11: "SYS_FUNC_EXIT", 12: "SYS_SLOG",
    13: "SYS_DEFRAG_START", 14: "SYS_RUNSTATE", 15: "SYS_POWER",
    16: "SYS_IPI", 17: "SYS_PAGEWAIT", 18: "SYS_TIMER",
    19: "SYS_DEFRAG_END", 20: "SYS_PROFILE", 21: "SYS_MAPNAME_64",
    22: "SYS_APS_PSTATS", 23: "SYS_APS_OSTATS", 24: "SYS_APS_INFO",
    25: "SYS_APS_JOIN", 26: "SYS_APS_THREAD", 27: "SYS_APS_PROCESS",
    28: "SYS_SCHED_CONF", 29: "SYS_IST_ATTACH", 30: "SYS_IST_DETACH",
    31: "SYS_PCTRACE", 32: "SYS_SEND_IPI",
}

# COMM (native QNX message passing) event names — verified 8/8 against
# traceprinter counts on traces/first.kev.
COMM_EVENTS = {
    0: "SND_MESSAGE",
    1: "SND_PULSE",
    2: "REC_MESSAGE",
    3: "REC_PULSE",
    4: "SND_PULSE_EXE",
    5: "SND_PULSE_DIS",
    10: "REPLY_MESSAGE",
    11: "MSG_ERROR",
}

# THREAD (PR_TH class) state events: the event number is the thread state,
# transcribed exactly from sys/states.h (STATE_* values, SDP 8.0).
THREAD_STATES = {
    0: "DEAD",
    1: "RUNNING",
    2: "READY",
    3: "STOPPED",
    4: "SEND",        # SEND-blocked on a channel (MsgSend)
    5: "RECEIVE",     # RECEIVE-blocked (MsgReceive)
    6: "REPLY",       # REPLY-blocked, waiting for the server to reply
    7: "MQ_SEND",
    8: "MQ_RECEIVE",
    9: "WAITPAGE",
    10: "SIGSUSPEND",
    11: "SIGWAITINFO",
    12: "NANOSLEEP",
    13: "MUTEX",
    14: "CONDVAR",
    15: "JOIN",
    16: "INTR",
    17: "SEM",
    18: "WAITCTX",
    19: "RWLOCK_READ",
    20: "RWLOCK_WRITE",
    21: "BARRIER",
    22: "PIPE",
    24: "CREATE",
    25: "DESTROY",
    26: "MUON_MUTEX",
    27: "TRACEBUFFER",
    28: "INTR_ATTACH_EV",
    29: "TIMER_DELEGATE",
    30: "SEND_NOTIFY",
}

# PR_TH process events (sys/trace.h _TRACE_PR_TH_*): the event number is a
# base (multiple of 64) rather than a thread state. The *_NAME variants are
# "wide" combined events: begin record carries the ids, continuation/end
# records carry the NUL-terminated name string, 8 bytes per record.
PROCESS_EVENTS = {
    64: "PROCCREATE",          # _TRACE_PR_TH_CREATE_P        (1 << 6)
    128: "PROCDESTROY",        # _TRACE_PR_TH_DESTROY_P       (2 << 6)
    192: "PROCCREATE_NAME",    # _TRACE_PR_TH_CREATE_P_NAME   (3 << 6)
    256: "PROCDESTROY_NAME",   # _TRACE_PR_TH_DESTROY_P_NAME  (4 << 6)
    320: "PROCTHREAD_NAME",    # _TRACE_PR_TH_NAME_T          (5 << 6)
    87: "CREATE_VT",           # STATE_CREATE + STATE_MAX(63)
    88: "DESTROY_VT",          # STATE_DESTROY + STATE_MAX(63)
}

# KERCALL class: the event number encodes the kernel call plus two flag
# bits (sys/trace.h): 0x200 = _NTO_TRACE_KERCALL64 (64-bit call variant),
# 0x80 = the call's EXIT (return) event; flag-clear is the ENTER event.
# The call number itself is event & 0x7f (_TRACE_MAX_KER_CALL_NUM = 128).
# Cross-verified against the SDP host traceprinter on traces/first.kev:
# its 1,581 printed KER_CALL lines are in exact bijection with the
# flag-clear (ENTER) logical events of this file.
KERCALL_EXIT_FLAG = 0x80
KERCALL_64_FLAG = 0x200

# Kernel call names, transcribed from sys/kercalls.h (__KER_* values).
KERCALL_NAMES = {
    0: "NOP", 1: "TRACE_EVENT", 2: "RING0", 3: "CACHE_CONTROL",
    4: "SYS_SRANDOM", 5: "MSG_REGISTER_EVENT", 6: "MSG_SEND_PULSEPTR",
    7: "SYS_CPUPAGE_GET", 8: "SYS_CPUPAGE_SET", 9: "MSG_PAUSE",
    10: "MSG_CURRENT", 11: "MSG_SENDV", 12: "MSG_SENDVNC",
    13: "MSG_ERROR", 14: "MSG_RECEIVEV", 15: "MSG_REPLYV",
    16: "MSG_READV", 17: "MSG_WRITEV", 19: "MSG_INFO",
    20: "MSG_SEND_PULSE", 21: "MSG_DELIVER_EVENT",
    24: "MSG_RECEIVEPULSEV", 25: "MSG_VERIFY_EVENT",
    26: "SIGNAL_KILL", 27: "SIGNAL_RETURN", 29: "SIGNAL_ACTION",
    30: "SIGNAL_PROCMASK", 31: "SIGNAL_SUSPEND", 32: "SIGNAL_WAITINFO",
    33: "SIGNAL_KILL_SIGVAL", 35: "CHANNEL_CREATE", 36: "CHANNEL_DESTROY",
    37: "CHANNEL_CTL", 39: "CONNECT_ATTACH", 40: "CONNECT_DETACH",
    41: "CONNECT_SERVER_INFO", 42: "CONNECT_CLIENT_INFO",
    43: "CONNECT_FLAGS", 44: "CONNECT_DUPFD", 46: "THREAD_CREATE",
    47: "THREAD_DESTROY", 49: "THREAD_DETACH", 50: "THREAD_JOIN",
    51: "THREAD_CANCEL", 52: "THREAD_CTL", 53: "THREAD_CTLEXT",
    55: "INTERRUPT_ATTACH", 56: "INTERRUPT_QUERY", 57: "INTERRUPT_DETACH",
    58: "INTERRUPT_WAIT", 59: "INTERRUPT_MASK", 60: "INTERRUPT_UNMASK",
    61: "INTERRUPT_UNBLOCK", 62: "INTERRUPT_CTL", 65: "CLOCK_TIME",
    66: "CLOCK_ADJUST", 67: "CLOCK_PERIOD", 68: "CLOCK_ID",
    70: "TIMER_CREATE", 71: "TIMER_DESTROY", 72: "TIMER_SETTIME",
    73: "TIMER_INFO", 74: "TIMER_ALARM", 75: "TIMER_TIMEOUT",
    76: "TIMER_DELEGATE", 77: "SYNC_RWLOCK", 78: "SYNC_CREATE",
    79: "SYNC_DESTROY", 80: "SYNC_MUTEX_LOCK", 81: "SYNC_MUTEX_UNLOCK",
    82: "SYNC_CONDVAR_WAIT", 83: "SYNC_CONDVAR_SIGNAL", 84: "SYNC_SEM_POST",
    85: "SYNC_SEM_WAIT", 86: "SYNC_CTL", 87: "SYNC_BARRIER_WAIT",
    88: "SCHED_GET", 89: "SCHED_SET", 90: "SCHED_YIELD", 91: "SCHED_INFO",
    92: "SCHED_CTL", 93: "MSG_QUEUE_OPEN", 94: "MSG_QUEUE_SEND",
    95: "MSG_QUEUE_RECEIVE", 96: "MSG_QUEUE_CLOSE", 97: "MSG_QUEUE_CTL",
    98: "PIPE_OPEN", 99: "PIPE_CTL", 100: "PIPE_CLOSE",
    104: "SYNC_TYPE_DESTROY", 105: "TEST", 106: "SYS_CUSTOM", 107: "BAD",
}


def kercall_number(ev: int) -> int:
    """Kernel call number of a KERCALL-class event (flags stripped)."""
    return ev & 0x7F


def kercall_name(ev: int) -> str:
    return KERCALL_NAMES.get(kercall_number(ev), f"KER_{kercall_number(ev)}")


class KevFormatError(ValueError):
    """Raised when a file is not a genuine tracelogger .kev capture."""


@dataclass
class KevHeader:
    fields: dict
    data_offset: int  # byte offset where the syspage blob ends / events begin

    @property
    def cycles_per_sec(self) -> int:
        return int(self.fields.get("TRACE_CYCLES_PER_SEC", "0"))

    @property
    def syspage_len(self) -> int:
        return int(self.fields.get("TRACE_SYSPAGE_LEN", "0"))


@dataclass
class Event:
    index: int
    cpu: int
    cls: int
    ev: int
    time_lo: int
    data0: int
    data1: int
    cycles: int = 0  # reconstructed full 64-bit cycle timestamp
    struct: int = 0  # header bits 30-31 (_TRACE_STRUCT_*): 0=S, 1=CB, 2=CC, 3=CE

    @property
    def class_name(self) -> str:
        return CLASS_NAMES.get(self.cls, f"CLASS{self.cls}")

    @property
    def event_name(self) -> str:
        if self.cls == 1:
            return CONTROL_EVENTS.get(self.ev, f"CONTROL_{self.ev}")
        if self.cls == 5:
            return SYSTEM_EVENTS.get(self.ev & ~0x200,
                                     f"SYSTEM_{self.ev}")
        if self.cls == 2:
            return kercall_name(self.ev)
        if self.cls == 7:
            return COMM_EVENTS.get(self.ev, f"COMM_{self.ev}")
        if self.cls == 4:
            if self.ev in PROCESS_EVENTS:
                return PROCESS_EVENTS[self.ev]
            return THREAD_STATES.get(self.ev, f"TH_{self.ev}")
        return f"{self.class_name}_{self.ev}"

    # KERCALL flag decode (cls == 2 only; see KERCALL_*_FLAG above).
    @property
    def kercall_is_exit(self) -> bool:
        return bool(self.ev & KERCALL_EXIT_FLAG)

    @property
    def kercall_is_64(self) -> bool:
        return bool(self.ev & KERCALL_64_FLAG)


@dataclass
class KevFile:
    header: KevHeader
    events: list = field(default_factory=list)
    buffer_events_total: int = 0  # sum of CONTROL:BUFFER num_events
    end_offset: int = 0
    file_size: int = 0

    @property
    def walk_ends_at_eof(self) -> bool:
        return self.end_offset == self.file_size

    @property
    def buffer_crosscheck_ok(self) -> bool:
        return self.buffer_events_total == len(self.events)


def parse_header(blob: bytes) -> KevHeader:
    """Parse the ASCII tracelogger header; reject non-genuine files."""
    if not blob.startswith(HEADER_BEGIN):
        raise KevFormatError(
            "not a genuine tracelogger .kev file: missing "
            "'TRACE_HEADER_BEGIN::' header (got %r)" % blob[:16]
        )
    end = blob.find(HEADER_END)
    if end < 0:
        raise KevFormatError("truncated .kev header: TRACE_HEADER_END not found")
    try:
        text = blob[len(HEADER_BEGIN):end].decode("ascii")
    except UnicodeDecodeError as exc:
        raise KevFormatError("non-ASCII .kev header") from exc
    # Header grammar: KEY::VALUE concatenated with NO separator — each value
    # runs directly into the next key. Keys are the fixed keyword set from
    # sys/trace.h (_TRACE_HEADER_KEYWORDS) plus TRACE_TRACELOGGER_ARGS, so
    # we locate every "KEY::" occurrence and slice values between them.
    keys = [
        "TRACE_FILE_NAME", "TRACE_DATE", "TRACE_VER_MAJOR", "TRACE_VER_MINOR",
        "TRACE_LITTLE_ENDIAN", "TRACE_BIG_ENDIAN", "TRACE_MIDDLE_ENDIAN",
        "TRACE_ENCODING", "TRACE_BOOT_DATE", "TRACE_CYCLES_PER_SEC",
        "TRACE_CPU_NUM", "TRACE_SYSNAME", "TRACE_NODENAME",
        "TRACE_SYS_RELEASE", "TRACE_SYS_VERSION", "TRACE_MACHINE",
        "TRACE_SYSPAGE_LEN", "TRACE_NORMALIZEDN", "TRACE_KERNEL_VERSION",
        "TRACE_TRACELOGGER_ARGS",
    ]
    hits = []
    for key in keys:
        pos = text.find(key + "::")
        if pos >= 0:
            hits.append((pos, key))
    hits.sort()
    fields = {}
    for i, (pos, key) in enumerate(hits):
        vstart = pos + len(key) + 2
        vend = hits[i + 1][0] if i + 1 < len(hits) else len(text)
        fields[key] = text[vstart:vend].strip()
    # Format gate: the fields this parser relies on must be present and
    # consistent with the one format it implements (tracelogger v2.x,
    # little-endian, 16-byte events). Other formats are rejected here,
    # not silently misread. This is a format check, not cryptographic
    # proof of origin; SYS_RELEASE/MACHINE are required to be present
    # but are not pinned to our capture's values.
    def require(key, ok, want):
        if not ok:
            raise KevFormatError(
                f"unsupported .kev header: {key}={fields.get(key)!r}, want {want}")

    require("TRACE_VER_MAJOR", fields.get("TRACE_VER_MAJOR") == "2", "'2'")
    require("TRACE_LITTLE_ENDIAN",
            fields.get("TRACE_LITTLE_ENDIAN") == "TRUE"
            and fields.get("TRACE_BIG_ENDIAN") != "TRUE"
            and fields.get("TRACE_MIDDLE_ENDIAN") != "TRUE",
            "little-endian TRUE")
    require("TRACE_ENCODING",
            fields.get("TRACE_ENCODING") == "16 byte events",
            "'16 byte events'")
    require("TRACE_SYSNAME", fields.get("TRACE_SYSNAME") == "QNX", "'QNX'")
    for key in ("TRACE_SYS_RELEASE", "TRACE_MACHINE"):
        require(key, bool(fields.get(key)), "present")
    for key, positive in (("TRACE_SYSPAGE_LEN", False),
                          ("TRACE_CYCLES_PER_SEC", True),
                          ("TRACE_CPU_NUM", True)):
        val = fields.get(key, "")
        require(key, val.isdigit() and (not positive or int(val) > 0),
                "positive integer" if positive else "non-negative integer")
    header_end = end + len(HEADER_END)
    return KevHeader(fields=fields, data_offset=header_end)


def parse(path: str) -> KevFile:
    """Parse a .kev file into header + event list with 64-bit timestamps."""
    with open(path, "rb") as fh:
        blob = fh.read()
    header = parse_header(blob)
    events_offset = header.data_offset + header.syspage_len
    if events_offset > len(blob):
        raise KevFormatError("syspage length overruns file size")

    kf = KevFile(header=header, file_size=len(blob))
    msb_by_cpu = {}  # per-CPU high bits of the cycle counter, from CONTROL:TIME
    off = events_offset
    idx = 0
    while off + RECORD_SIZE <= len(blob):
        hword, time_lo, d0, d1 = RECORD.unpack_from(blob, off)
        cls = (hword >> 10) & 0x1F
        ev = hword & 0x3FF
        cpu = (hword >> 24) & 0x3F
        if cls == 1 and ev == 1:  # CONTROL:TIME — data = (msb, lsb) of counter
            msb_by_cpu[cpu] = d0
        if cls == 1 and ev == 2:  # CONTROL:BUFFER — data = (sequence, num_events)
            kf.buffer_events_total += d1
        cycles = (msb_by_cpu.get(cpu, 0) << 32) | time_lo
        kf.events.append(Event(index=idx, cpu=cpu, cls=cls, ev=ev,
                               time_lo=time_lo, data0=d0, data1=d1,
                               cycles=cycles, struct=(hword >> 30) & 0x3))
        idx += 1
        off += RECORD_SIZE
    kf.end_offset = off
    return kf


@dataclass
class LogicalEvent:
    """One logical trace event: a simple record, or a combined sequence
    (CB, CC*, CE records with identical class/event/cpu) merged into one.

    `words` is the concatenation of every member record's (data0, data1)
    in file order — the event's full payload. Verified on traces/first.kev:
    merging this way reproduces traceprinter's output exactly (1,581/1,581
    KERCALL ENTER lines; 115/115 process/thread names, in order).
    """
    index: int          # record index of the first member record
    cpu: int
    cls: int
    ev: int
    cycles: int         # 64-bit timestamp of the first member record
    words: list         # payload u32 words, in order
    n_records: int = 1

    @property
    def class_name(self) -> str:
        return CLASS_NAMES.get(self.cls, f"CLASS{self.cls}")

    @property
    def event_name(self) -> str:
        if self.cls == 2:
            return kercall_name(self.ev)
        if self.cls == 4 and self.ev in PROCESS_EVENTS:
            return PROCESS_EVENTS[self.ev]
        if self.cls == 4:
            return THREAD_STATES.get(self.ev, f"TH_{self.ev}")
        if self.cls == 7:
            return COMM_EVENTS.get(self.ev, f"COMM_{self.ev}")
        if self.cls == 1:
            return CONTROL_EVENTS.get(self.ev, f"CONTROL_{self.ev}")
        if self.cls == 5:
            return SYSTEM_EVENTS.get(self.ev & ~0x200,
                                     f"SYSTEM_{self.ev}")
        return f"{self.class_name}_{self.ev}"

    def thread_state(self):
        """PR_TH thread-state payload: (pid, tid, priority, policy).

        Begin record carries (pid, tid); a combined sequence's final (CE)
        record carries (priority, policy). Simple records have no
        priority/policy (None). Only meaningful for cls==4, ev<64.
        """
        pid, tid = self.words[0], self.words[1]
        prio = policy = None
        if self.n_records > 1:
            prio, policy = self.words[-2], self.words[-1]
        return pid, tid, prio, policy

    def process_event(self):
        """PR_TH process-event payload as a dict, or None if not one.

        PROCCREATE[_NAME]:  words = (ppid, pid, name-bytes...)
        PROCDESTROY[_NAME]: words = (ppid, pid, name-bytes...)
        PROCTHREAD_NAME:    words = (pid, tid, name-bytes...)
        The name is the NUL-terminated string packed little-endian into
        the payload words after the two id words (wide events only).
        """
        if self.cls != 4 or self.ev not in PROCESS_EVENTS:
            return None
        kind = PROCESS_EVENTS[self.ev]
        out = {"kind": kind, "index": self.index, "cycles": self.cycles}
        if kind == "PROCTHREAD_NAME":
            out["pid"], out["tid"] = self.words[0], self.words[1]
        else:
            out["ppid"], out["pid"] = self.words[0], self.words[1]
        if kind.endswith("_NAME") or kind == "PROCTHREAD_NAME":
            raw = b"".join(struct.pack("<I", w) for w in self.words[2:])
            out["name"] = raw.split(b"\x00")[0].decode("ascii", "replace")
        return out


def logical_events(kf: KevFile) -> list:
    """Merge a parsed file's records into logical events (see LogicalEvent)."""
    out = []
    events = kf.events
    i = 0
    while i < len(events):
        e = events[i]
        if e.struct == 1:  # combined begin: gather CC/CE with same cls/ev/cpu
            words = [e.data0, e.data1]
            j = i + 1
            while j < len(events):
                n = events[j]
                if n.struct not in (2, 3) or n.cls != e.cls or n.ev != e.ev \
                        or n.cpu != e.cpu:
                    break
                words += [n.data0, n.data1]
                j += 1
                if n.struct == 3:
                    break
            out.append(LogicalEvent(index=e.index, cpu=e.cpu, cls=e.cls,
                                    ev=e.ev, cycles=e.cycles, words=words,
                                    n_records=j - i))
            i = j
        elif e.struct == 0:
            out.append(LogicalEvent(index=e.index, cpu=e.cpu, cls=e.cls,
                                    ev=e.ev, cycles=e.cycles,
                                    words=[e.data0, e.data1], n_records=1))
            i += 1
        else:  # stray continuation/end without a begin: keep as its own event
            out.append(LogicalEvent(index=e.index, cpu=e.cpu, cls=e.cls,
                                    ev=e.ev, cycles=e.cycles,
                                    words=[e.data0, e.data1], n_records=1))
            i += 1
    return out


def process_table(kf: KevFile) -> dict:
    """Process/thread identity from PR_TH process events.

    Returns {"processes": {pid: name}, "threads": {(pid, tid): name},
    "events": [process_event dicts in file order]}. Processes/threads the
    trace never named are simply absent (mid-session captures name only
    what they create) — callers must treat names as optional enrichment.
    """
    processes = {}
    threads = {}
    events = []
    for lev in logical_events(kf):
        pe = lev.process_event()
        if pe is None:
            continue
        events.append(pe)
        if "name" not in pe:
            continue
        if pe["kind"] == "PROCTHREAD_NAME":
            threads[(pe["pid"], pe["tid"])] = pe["name"]
        else:
            processes[pe["pid"]] = pe["name"]
    return {"processes": processes, "threads": threads, "events": events}


def summary(path: str) -> dict:
    kf = parse(path)
    by_class = Counter(e.class_name for e in kf.events)
    by_pair = Counter((e.class_name, e.event_name) for e in kf.events)
    pids = {e.data0 for e in kf.events if e.cls == 4}
    cps = kf.header.cycles_per_sec
    span_cycles = 0
    duration_s = 0.0
    if kf.events and cps:
        span_cycles = max(e.cycles for e in kf.events) - min(e.cycles for e in kf.events)
        duration_s = span_cycles / cps
    return {
        "file": path,
        "file_size_bytes": kf.file_size,
        "header": kf.header.fields,
        "events_offset": kf.header.data_offset + kf.header.syspage_len,
        "total_events": len(kf.events),
        "distinct_class_event_pairs": len(by_pair),
        "events_by_class": dict(by_class.most_common()),
        "top_events": [
            {"class": c, "event": n, "count": cnt}
            for (c, n), cnt in by_pair.most_common(15)
        ],
        "distinct_pids_in_thread_events": len(pids),
        "cycles_span": span_cycles,
        "duration_seconds": round(duration_s, 6),
        "validation": {
            "walk_ends_at_eof": kf.walk_ends_at_eof,
            "buffer_num_events_sum": kf.buffer_events_total,
            "buffer_crosscheck_ok": kf.buffer_crosscheck_ok,
        },
    }


def thread_states(path: str) -> dict:
    """Per-thread state-event counts (pid/tid from THREAD event data)."""
    kf = parse(path)
    per_thread = {}
    for e in kf.events:
        if e.cls != 4:
            continue
        key = (e.data0, e.data1)
        per_thread.setdefault(key, Counter())[e.event_name] += 1
    return {
        "threads_seen": len(per_thread),
        "threads": [
            {"pid": pid, "tid": tid, "states": dict(cnt)}
            for (pid, tid), cnt in sorted(per_thread.items())
        ],
    }


def processes(path: str) -> dict:
    """Decoded process/thread name table (PR_TH process events)."""
    kf = parse(path)
    table = process_table(kf)
    return {
        "file": path,
        "process_events": len(table["events"]),
        "processes_named": len(table["processes"]),
        "threads_named": len(table["threads"]),
        "processes": {str(pid): name
                      for pid, name in sorted(table["processes"].items())},
        "threads": {f"{pid}/{tid}": name
                    for (pid, tid), name in sorted(table["threads"].items())},
    }


def main(argv):
    if len(argv) < 3 or argv[1] not in ("summary", "threads", "procs"):
        print(__doc__)
        print("usage: kevparse.py {summary|threads|procs} <file.kev>")
        return 2
    try:
        if argv[1] == "summary":
            out = summary(argv[2])
        elif argv[1] == "threads":
            out = thread_states(argv[2])
        else:
            out = processes(argv[2])
    except KevFormatError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
