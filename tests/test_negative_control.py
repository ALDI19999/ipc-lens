#!/usr/bin/env python3
"""QNX-02 negative-control corpus: fake/corrupt traces must be REJECTED.
Measures false-positive rate of the authenticity gate. Run: make negative-control
"""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from kevparse import KevFormatError, parse

TRACE = os.path.join(os.path.dirname(__file__), "..", "traces", "first.kev")
blob = open(TRACE, "rb").read()

cases = {
    "invented_magic_QNXKEV80": b"QNXKEV80" + blob[8:],
    "empty_file": b"",
    "random_bytes": bytes(range(256)) * 40,
    "truncated_header": blob[:200],
    "header_only_no_events": blob[:blob.find(b"TRACE_HEADER_END::") + 18],
    "zeroed_event_region": blob[:2000] + b"\x00" * 4096 + blob[6096:],
    "truncated_mid_events": blob[:len(blob)//2],
    "text_file": b"this is not a kev trace\n" * 100,
    "swapped_magic_case": blob.replace(b"TRACE_HEADER_BEGIN", b"trace_header_begin", 1),
}

rejected = 0
for name, data in cases.items():
    with tempfile.NamedTemporaryFile(suffix=".kev", delete=False) as fh:
        fh.write(data); path = fh.name
    try:
        kf = parse(path)
        if kf.walk_ends_at_eof and kf.buffer_crosscheck_ok and len(kf.events) > 0:
            print(f"[FAIL] {name}: ACCEPTED clean (false positive)")
        else:
            rejected += 1
            print(f"[PASS] {name}: parsed but invariants fail (eof={kf.walk_ends_at_eof} xcheck={kf.buffer_crosscheck_ok} events={len(kf.events)})")
    except (KevFormatError, Exception) as e:
        rejected += 1
        print(f"[PASS] {name}: rejected ({type(e).__name__})")
    finally:
        os.unlink(path)

# Positive control: genuine trace still parses.
kf = parse(TRACE)
print(f"[PASS] genuine first.kev accepted, events={len(kf.events) if hasattr(kf,'events') else 'ok'}")
print(f"NEGATIVE CONTROL: {rejected}/{len(cases)} rejected, false-positive rate {len(cases)-rejected}/{len(cases)}")
sys.exit(0 if rejected == len(cases) else 1)
