#!/usr/bin/env python3
"""Negative-control corpus: fake/corrupt traces must not pass as genuine.

Measures the false-positive rate of the format + invariant gates.
A case passes only if it is rejected with KevFormatError, or it parses
but fails the EOF / CONTROL:BUFFER invariants (printed per case, so
"rejected" is never claimed for a file that merely parsed badly).
Any other exception is a failure, not a rejection.
Run: make negative-control
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from kevparse import KevFormatError, parse  # noqa: E402

TRACE = os.path.join(os.path.dirname(__file__), "..", "traces", "first.kev")
with open(TRACE, "rb") as fh:
    blob = fh.read()

cases = {
    "invented_magic_QNXKEV80": b"QNXKEV80" + blob[8:],
    "empty_file": b"",
    "random_bytes": bytes(range(256)) * 40,
    "truncated_header": blob[:200],
    "header_only_no_events":
        blob[:blob.find(b"TRACE_HEADER_END::") + len(b"TRACE_HEADER_END::")],
    "zeroed_event_region": blob[:2000] + b"\x00" * 4096 + blob[6096:],
    "truncated_mid_events": blob[:len(blob) // 2],
    "text_file": b"this is not a kev trace\n" * 100,
    "swapped_magic_case":
        blob.replace(b"TRACE_HEADER_BEGIN", b"trace_header_begin", 1),
    "tampered_version_major":
        blob.replace(b"TRACE_VER_MAJOR::2", b"TRACE_VER_MAJOR::9", 1),
    "tampered_big_endian":
        blob.replace(b"TRACE_LITTLE_ENDIAN::TRUE",
                     b"TRACE_BIG_ENDIAN::TRUE", 1),
    "tampered_encoding":
        blob.replace(b"16 byte events", b"32 byte events", 1),
    "negative_syspage_len":
        blob.replace(b"TRACE_SYSPAGE_LEN::2384",
                     b"TRACE_SYSPAGE_LEN::-999", 1),
}

rejected = 0
for name, data in cases.items():
    with tempfile.NamedTemporaryFile(suffix=".kev", delete=False) as fh:
        fh.write(data)
        path = fh.name
    try:
        kf = parse(path)
        if kf.walk_ends_at_eof and kf.buffer_crosscheck_ok and kf.events:
            print(f"[FAIL] {name}: ACCEPTED clean (false positive)")
        else:
            rejected += 1
            print(f"[PASS] {name}: parsed but invariants fail "
                  f"(eof={kf.walk_ends_at_eof} "
                  f"xcheck={kf.buffer_crosscheck_ok} "
                  f"events={len(kf.events)})")
    except KevFormatError as exc:
        rejected += 1
        print(f"[PASS] {name}: rejected ({exc})")
    except Exception as exc:  # a crash is not a rejection
        print(f"[FAIL] {name}: unexpected {type(exc).__name__}: {exc}")
    finally:
        os.unlink(path)

# Positive control: genuine trace still parses clean.
kf = parse(TRACE)
assert kf.walk_ends_at_eof and kf.buffer_crosscheck_ok and kf.events
print(f"[OK] genuine first.kev accepted, events={len(kf.events)}")
print(f"NEGATIVE CONTROL: {rejected}/{len(cases)} rejected or "
      f"invariant-caught, false-positive rate "
      f"{len(cases) - rejected}/{len(cases)}")
sys.exit(0 if rejected == len(cases) else 1)
