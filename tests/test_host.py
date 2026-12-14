#!/usr/bin/env python3
"""Host-side verification for IPC Lens — no QNX SDP, no license, no API key.

Replays the committed genuine tracelogger capture (traces/first.kev) through
our own parser and checks the invariants that back the project's main claim:
this tool really does read real QNX 8.0 kernel traces.

Run via:  make test-host
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

from kevparse import KevFormatError, parse, parse_header  # noqa: E402

TRACE = os.path.join(os.path.dirname(__file__), "..", "traces", "first.kev")

failures = []


def check(name, cond, detail=""):
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}")
    if not cond:
        failures.append(name)


def main():
    with open(TRACE, "rb") as fh:
        blob = fh.read()

    # 1. Genuine tracelogger header (this is the authenticity claim).
    header = parse_header(blob)
    check("genuine TRACE_HEADER_BEGIN header",
          header.data_offset > 0 and bool(header.fields))
    check("trace is from QNX 8.0.0",
          header.fields.get("TRACE_SYSNAME") == "QNX"
          and header.fields.get("TRACE_SYS_RELEASE") == "8.0.0",
          f"(sysname={header.fields.get('TRACE_SYSNAME')}, "
          f"release={header.fields.get('TRACE_SYS_RELEASE')})")
    check("16 byte events encoding",
          header.fields.get("TRACE_ENCODING") == "16 byte events")

    # 2. A file with an invented magic must be rejected, not parsed.
    try:
        parse_header(b"QNXKEV80" + b"\x00" * 64)
        rejected = False
    except KevFormatError:
        rejected = True
    check("invented-magic file rejected", rejected)

    # 3. Full walk invariants on the real capture.
    kf = parse(TRACE)
    check("event walk ends exactly at EOF", kf.walk_ends_at_eof,
          f"(end={kf.end_offset}, size={kf.file_size})")
    check("CONTROL:BUFFER num_events cross-check",
          kf.buffer_crosscheck_ok,
          f"(sum={kf.buffer_events_total}, walked={len(kf.events)})")
    check("expected event count for first.kev", len(kf.events) == 19578,
          f"(got {len(kf.events)})")
    classes = {e.cls for e in kf.events}
    check("IPC-relevant classes present (THREAD=4, COMM=7)",
          4 in classes and 7 in classes)
    comm_names = {e.event_name for e in kf.events if e.cls == 7}
    check("COMM message-passing events decoded",
          {"SND_MESSAGE", "REC_MESSAGE", "REPLY_MESSAGE"} <= comm_names,
          f"({sorted(comm_names)})")
    check("timestamps reconstructed (nonzero span)",
          max(e.cycles for e in kf.events) > min(e.cycles for e in kf.events))

    print()
    if failures:
        print(f"test-host: {len(failures)} FAILURE(S): {failures}")
        return 1
    print("test-host: ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
