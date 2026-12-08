#!/usr/bin/env python3
"""report.py — IPC Lens report builder (design §5).

Turns a parsed capture (kevparse.KevFile) plus the deterministic
detector output (detect.analyze) into the three standard outputs:

  * a human-readable text summary (design §5.1, four sections),
  * a structured JSON findings document (design §5.2, schema 1.0),
  * a SARIF 2.1.0 export (design §5 stretch goal).

The report layer adds NO findings of its own: every number comes from
the parser's validation invariants or from detect.analyze(). Where a
detector does not carry a value (e.g. absolute cycle bounds of a
deadlock overlap, whose member edges live on different CPUs), the
report emits null and says why — values are never invented to fill
the schema.

Clock honesty (see waitfor.py): durations are reported only where the
detector found the member timestamps mutually consistent; a finding
with clock_skew=true carries duration null in JSON and an explicit
"clock skew" note in text.

Verification diff (design §6): given a before/after pair of reports,
verification_diff() compares total measurable blocking cycles and
finding counts. A patch earns "verified" only when the after-report
shows the before-findings gone AND total blocking cycles decreased —
the same gate the design sets for the patch loop.

CLI:
    python3 src/report.py TRACE.kev [--json out.json]
                                    [--sarif out.sarif.json]
                                    [--compare AFTER.kev]
                                    [--out report.txt]
Without --out the text report goes to stdout.
"""

from __future__ import annotations

import json
import os
import sys

import recommend

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

TIMING_CAVEAT = "offline_kernel_cycles_qemu_tcg"

# Canonical one-line fix for the _NTO_CHF_FIXED_PRIORITY pattern
# (design §4.2/§6). This is the offline rule-based template: the file
# name is a placeholder for the target project's server source.
FIXED_PRIORITY_PATCH = (
    "--- a/server.c\n"
    "+++ b/server.c\n"
    "@@ -1,1 +1,1 @@\n"
    "-    chid = ChannelCreate(_NTO_CHF_FIXED_PRIORITY);\n"
    "+    chid = ChannelCreate(0);\n"
)


def _node_str(node):
    pid, tid = node
    return f"{pid}:{tid}" if tid is not None else f"{pid}:*"


def _participant(node, role, name=None):
    p = {"pid": node[0], "tid": node[1], "role": role}
    if name:
        p["name"] = name
    return p


# --------------------------------------------------------------------------
# Finding conversion (detect.analyze output -> design §5.2 findings)
# --------------------------------------------------------------------------
def _deadlock_finding(i, d):
    names = d.get("thread_names") or [None] * len(d["threads"])
    participants = [
        _participant(tuple(t), "cycle_member", n)
        for t, n in zip(d["threads"], names)
    ]
    chain = [
        {
            "from": _node_str(tuple(e["client"])),
            "to": _node_str(tuple(e["server"])),
            "state": f"{e['kind']}-blocked",
            "event_index": e["start_index"],
        }
        for e in d["edges"]
    ]
    cycle = " -> ".join(_node_str(tuple(t)) for t in d["threads"])
    level = d.get("level", "thread")
    return {
        "id": f"IPCLENS-DL-{i:03d}",
        "kind": "ipc_deadlock",
        "severity": "critical",
        # A thread-level cycle is proven thread-by-thread. A
        # process-level cycle is proven between processes — the
        # existence of the deadlock is measured, but at least one
        # leg's receiving thread is not identifiable from the trace,
        # so confidence is stated one notch lower.
        "confidence": "high" if level == "thread" else "medium",
        "cycle_level": level,
        "time_window": {
            # Absolute cycle bounds of the overlap are not carried by
            # the detector (member edges may sit on different CPUs);
            # the overlap duration is what is measured.
            "start_cycles": None,
            "end_cycles": None,
            "duration_cycles": d["overlap_cycles"],
            "duration_sec_est": d["overlap_seconds"],
            "window_records": d["overlap_records"],
            "clock_skew": d["clock_skew"],
            "unresolved_at_eof": d["unresolved_at_eof"],
        },
        "participants": participants,
        "causal_chain": chain,
        "evidence_event_indices": [e["start_index"] for e in d["edges"]],
        "suspected_root_cause": (
            f"Cyclic wait {cycle} -> back to start: every member is "
            "blocked on the next and no member can proceed. The cycle "
            "edges overlap in the recorded stream and "
            + ("at least one member was still blocked at end of "
               "trace." if d["unresolved_at_eof"] else
               "the overlap window is recorded above.")
            + (f" Cycle level: process. {d['note']}"
               if level == "process" and d.get("note") else
               " Cycle level: thread (every leg resolved to a "
               "thread)." if level == "thread" else "")
        ),
        "recommendation": {
            "source": "rule_based_offline",
            "action": (
                "Break the wait cycle: impose a global ordering on "
                "the message sends that form the cycle, move one leg "
                "to an asynchronous pulse + callback, or bound one "
                "leg with a timed send so the cycle cannot persist."
            ),
            "patch_diff": None,
            "verification_status": "unverified",
        },
    }


def _inversion_finding(i, v):
    participants = [
        _participant(tuple(v["client"]), "client_high",
                     v.get("client_name")),
        _participant(tuple(v["server"]), "server", v.get("server_name")),
    ]
    for m in v["mediums"]:
        participants.append(
            _participant(tuple(m["thread"]), "hog_medium", m.get("name")))
    return {
        "id": f"IPCLENS-PI-{i:03d}",
        "kind": "priority_inversion",
        "severity": "high",
        # The detection itself is index-ordered (causal); only the
        # duration magnitude depends on cross-CPU cycle consistency.
        "confidence": "medium" if v["clock_skew"] else "high",
        "time_window": {
            "start_cycles": None,
            "end_cycles": None,
            "start_index": v["start_index"],
            "end_index": v["end_index"],
            "duration_cycles": v["window_cycles"],
            "duration_sec_est": v["window_seconds"],
            "window_records": v["window_records"],
            "clock_skew": v["clock_skew"],
        },
        "participants": participants,
        "causal_chain": [
            {
                "from": _node_str(tuple(v["client"])),
                "to": _node_str(tuple(v["server"])),
                "state": None,  # detector does not carry the block kind
                "event_index": v["start_index"],
            }
        ],
        "evidence_event_indices": [
            x for x in (v["start_index"], v["end_index"]) if x is not None
        ],
        "suspected_root_cause": v["note"],
        "fixed_priority_suspect": v["fixed_priority_suspect"],
        "client_priority": v["client_priority"],
        "server_base_priority": v["server_base_priority"],
        "server_max_priority_running": v["server_max_priority_running"],
        "inheritance_observed": v["inheritance_observed"],
        "recommendation": {
            "source": "rule_based_offline",
            "action": (
                "Restore priority inheritance on the server's channel: "
                "remove _NTO_CHF_FIXED_PRIORITY from ChannelCreate() "
                "(canonical one-line fix, design §4.2). If the flag is "
                "absent, raise the server's base priority or bound the "
                "medium-priority work that preempts it."
            ),
            "patch_diff": FIXED_PRIORITY_PATCH
            if v["fixed_priority_suspect"] else None,
            "verification_status": "unverified",
        },
    }


def _aps_finding(i, f):
    return {
        "id": f"IPCLENS-APS-{i:03d}",
        "kind": "aps_anomaly",
        "severity": "high",
        # The bankruptcy was detected and recorded by the kernel's
        # own APS scheduler; the detector reads the event out of the
        # stream, so confidence is high even though the partition's
        # identity is not decoded (SDP 8.0 publishes no payload
        # layout for APS trace events).
        "confidence": "high",
        "time_window": {
            "start_cycles": f["cycles"],
            "end_cycles": f["cycles"],
            "duration_cycles": None,
            "duration_sec_est": None,
            "window_records": 1,
            "clock_skew": False,
            "unresolved_at_eof": False,
        },
        "participants": [],
        "causal_chain": [
            {
                "from": "APS scheduler (kernel)",
                "to": "partition",
                "state": "bankruptcy-detected (APS_BNKR)",
                "event_index": f["event_index"],
            }
        ],
        "evidence_event_indices": [f["event_index"]],
        "suspected_root_cause": (
            "The kernel's adaptive partitioning scheduler declared a "
            "partition bankrupt (APS_BNKR): the partition consumed "
            "its guaranteed CPU budget for the window and had no "
            "banked time left, so its threads were throttled to the "
            "partition's minimum until the next window. The event is "
            "the kernel's own record; the partition's name is not "
            "decoded because SDP 8.0 publishes no payload layout for "
            "APS trace events."
        ),
        "recommendation": {
            "source": "rule_based_offline",
            "action": (
                "Raise the partition's guaranteed budget or lengthen "
                "its window, move the bursty workload's peak out of "
                "the contended window, or split the workload so the "
                "burst runs in a partition with banked headroom; "
                "then re-capture and confirm no APS_BNKR is emitted."
            ),
            "patch_diff": None,
            "verification_status": "unverified",
        },
    }


# --------------------------------------------------------------------------
# Report assembly
# --------------------------------------------------------------------------
def build_report(kf, trace_name: str, analysis: dict) -> dict:
    """Assemble the design §5.2 JSON report dict from parser + detectors."""
    fields = kf.header.fields
    findings = []
    for i, d in enumerate(analysis["deadlocks"], 1):
        findings.append(_deadlock_finding(i, d))
    for i, v in enumerate(analysis["inversions"], 1):
        findings.append(_inversion_finding(i, v))
    for i, f in enumerate(analysis["aps"]["findings"], 1):
        findings.append(_aps_finding(i, f))

    blocking_cycles = 0
    for f in findings:
        dur = f["time_window"]["duration_cycles"]
        if dur is not None:
            blocking_cycles += dur

    return {
        "schema_version": "1.0",
        "trace_meta": {
            "file": trace_name,
            "sys_release": fields.get("TRACE_SYS_RELEASE"),
            "cpu_num": int(fields.get("TRACE_CPU_NUM", "0") or 0),
            "cycles_per_sec": kf.header.cycles_per_sec,
            "timing_caveat": TIMING_CAVEAT,
        },
        "validation": {
            "header_valid": True,  # parse() raises on a bad header
            "event_count_walked": len(kf.events),
            "buffer_num_events_sum": kf.buffer_events_total,
            "buffer_crosscheck_ok": kf.buffer_crosscheck_ok,
            "eof_aligned": kf.walk_ends_at_eof,
            "invalid_class_count": sum(1 for e in kf.events if e.cls > 21),
        },
        "edges": {
            "total": analysis["edges"],
            "closed": analysis["edges_closed"],
            "server_resolved": analysis["edges_server_resolved"],
            "server_resolved_backward": analysis.get(
                "edges_server_resolved_backward", 0),
            "unmatched_closers": analysis["unmatched_closers"],
        },
        "detectors": {
            "inversion_stats": analysis["inversion_stats"],
            "aps": analysis["aps"],
        },
        "findings": findings,
        "summary": {
            "findings_total": len(findings),
            "by_kind": {
                "ipc_deadlock": len(analysis["deadlocks"]),
                "priority_inversion": len(analysis["inversions"]),
                "aps_anomaly": len(analysis["aps"]["findings"]),
            },
            "aps_status": analysis["aps"]["status"],
            "blocking_cycles_total": blocking_cycles,
        },
    }


def verification_diff(before: dict, after: dict) -> dict:
    """Design §6 gate: findings resolved AND blocking cycles decreased."""
    b, a = before["summary"], after["summary"]
    kinds_before = {f["kind"] for f in before["findings"]}
    kinds_after = {f["kind"] for f in after["findings"]}
    return {
        "before_trace": before["trace_meta"]["file"],
        "after_trace": after["trace_meta"]["file"],
        "blocking_cycles_before": b["blocking_cycles_total"],
        "blocking_cycles_after": a["blocking_cycles_total"],
        "findings_before": b["findings_total"],
        "findings_after": a["findings_total"],
        "finding_kinds_resolved": sorted(kinds_before - kinds_after),
        "findings_resolved": (
            a["findings_total"] == 0
            and a["blocking_cycles_total"] < b["blocking_cycles_total"]
        ),
    }


# --------------------------------------------------------------------------
# Text rendering (design §5.1)
# --------------------------------------------------------------------------
def _fmt_dur(tw):
    if tw["clock_skew"]:
        return "duration not measurable (cross-CPU clock skew)"
    if tw["duration_sec_est"] is not None:
        return (f"{tw['duration_cycles']} cycles "
                f"(~{tw['duration_sec_est']} s, kernel cycles, "
                "QEMU-TCG caveat)")
    return "duration not measurable"


def render_text(report: dict, vdiff: dict = None) -> str:
    meta, val = report["trace_meta"], report["validation"]
    edges, summ = report["edges"], report["summary"]
    lines = []
    lines.append("IPC LENS — TRACE REPORT")
    lines.append("=" * 60)
    lines.append("")
    lines.append("[1] Trace & validation")
    lines.append(f"  File:            {meta['file']}")
    lines.append(f"  QNX release:     {meta['sys_release']}")
    lines.append(f"  CPUs:            {meta['cpu_num']}")
    lines.append(f"  Cycles/sec:      {meta['cycles_per_sec']}")
    lines.append(f"  Records walked:  {val['event_count_walked']}")
    lines.append(
        f"  BUFFER check:    "
        f"{'OK' if val['buffer_crosscheck_ok'] else 'MISMATCH'} "
        f"(sum={val['buffer_num_events_sum']})")
    lines.append(
        f"  EOF aligned:     {'yes' if val['eof_aligned'] else 'NO'}")
    lines.append(f"  Invalid classes: {val['invalid_class_count']}")
    lines.append(
        "  Timing caveat:   durations derive from kernel cycle "
        "counters of an offline capture (QEMU-TCG); they are relative "
        "before/after metrics, never real-time latency claims.")
    lines.append(
        f"  Wait-for edges:  {edges['total']} "
        f"(closed {edges['closed']}, server-resolved "
        f"{edges['server_resolved']} "
        f"[{edges.get('server_resolved_backward', 0)} via backward "
        f"window], unmatched closers {edges['unmatched_closers']})")
    lines.append("")
    lines.append("[2] Findings summary")
    lines.append(f"  ipc_deadlock:       {summ['by_kind']['ipc_deadlock']}")
    lines.append(
        f"  priority_inversion: {summ['by_kind']['priority_inversion']}")
    aps = report["detectors"]["aps"]
    nonzero = [f"{k}={v}" for k, v in aps.get("census", {}).items() if v]
    census_str = ", ".join(nonzero) if nonzero else "all zero"
    lines.append(
        f"  aps_anomaly:        {summ['by_kind']['aps_anomaly']} "
        f"(APS evaluation: {summ['aps_status']}; "
        f"{aps.get('aps_events_total', 0)} APS events among "
        f"{aps.get('system_events_total', 0)} SYSTEM events; "
        f"census: {census_str})")
    lines.append(f"  APS note: {aps.get('reason', '')}")
    st = report["detectors"]["inversion_stats"]
    lines.append(
        f"  Inversion detector: {st['examined']} edges examined, "
        f"{st['skipped_no_server_thread']} skipped (server thread "
        f"unresolved), {st['skipped_no_client_priority']} skipped "
        f"(client priority unknown)")
    lines.append(
        f"  Total measurable blocking: {summ['blocking_cycles_total']} "
        "cycles (findings with consistent timestamps only)")
    lines.append("")
    lines.append("[3] Causal chains")
    if not report["findings"]:
        lines.append("  (no findings — detectors silent on this capture)")
    for f in report["findings"]:
        tw = f["time_window"]
        lvl = (f" cycle_level={f['cycle_level']}"
               if f["kind"] == "ipc_deadlock" else "")
        lines.append(
            f"  {f['id']} [{f['kind']}] severity={f['severity']} "
            f"confidence={f['confidence']}{lvl}")
        for c in f["causal_chain"]:
            state = f" ({c['state']})" if c.get("state") else ""
            lines.append(
                f"    {c['from']} -> {c['to']}{state} "
                f"@record {c['event_index']}")
        for p in f["participants"]:
            name = f" '{p['name']}'" if p.get("name") else ""
            lines.append(
                f"    participant {_node_str((p['pid'], p['tid']))} "
                f"role={p['role']}{name}")
        lines.append(f"    window: {_fmt_dur(tw)}; "
                     f"{tw['window_records']} records")
        lines.append(
            f"    evidence records: {f['evidence_event_indices']}")
        lines.append(f"    root cause: {f['suspected_root_cause']}")
    lines.append("")
    lines.append("[4] Recommendations & verification")
    if not report["findings"]:
        lines.append("  (nothing to recommend — no findings)")
    for f in report["findings"]:
        rec = f["recommendation"]
        lines.append(f"  {f['id']}: {rec['action']}")
        lines.append(
            f"    source={rec['source']} "
            f"verification={rec['verification_status']}")
        if rec["patch_diff"]:
            lines.append("    patch template:")
            for ln in rec["patch_diff"].splitlines():
                lines.append(f"      {ln}")
    if vdiff is not None:
        lines.append("")
        lines.append("  Verification diff (before -> after):")
        lines.append(
            f"    blocking cycles: {vdiff['blocking_cycles_before']} "
            f"-> {vdiff['blocking_cycles_after']}")
        lines.append(
            f"    findings: {vdiff['findings_before']} -> "
            f"{vdiff['findings_after']}")
        lines.append(
            f"    findings resolved: "
            f"{'YES' if vdiff['findings_resolved'] else 'NO'}")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# SARIF 2.1.0 export (stretch, design §5)
# --------------------------------------------------------------------------
_SARIF_RULES = {
    "ipc_deadlock": ("IPCLENS/deadlock", "IPC deadlock (wait-for cycle)"),
    "priority_inversion": ("IPCLENS/priority-inversion",
                           "Unbounded priority inversion"),
    "aps_anomaly": ("IPCLENS/aps-bankruptcy",
                    "APS partition bankruptcy (kernel APS_BNKR event)"),
}


def to_sarif(report: dict) -> dict:
    rules = []
    for kind, (rid, name) in _SARIF_RULES.items():
        rules.append({
            "id": rid,
            "name": name,
            "shortDescription": {"text": name},
            "fullDescription": {
                "text": f"IPC Lens deterministic detector finding: {name}."
            },
            "defaultConfiguration": {"level": "error"},
        })
    results = []
    for f in report["findings"]:
        rid, _ = _SARIF_RULES[f["kind"]]
        chain = "; ".join(
            f"{c['from']} -> {c['to']}" for c in f["causal_chain"])
        results.append({
            "ruleId": rid,
            "level": "error" if f["severity"] in ("critical", "high")
            else "warning",
            "message": {
                "text": f"{f['kind']}: {chain}. "
                        f"{f['suspected_root_cause']}"
            },
            "locations": [{
                "physicalLocation": {
                    "artifactLocation": {
                        "uri": report["trace_meta"]["file"]
                    }
                }
            }],
            "partialFingerprints": {"ipclensFindingId": f["id"]},
            "properties": {
                "confidence": f["confidence"],
                "evidence_event_indices": f["evidence_event_indices"],
            },
        })
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {
                "driver": {
                    "name": "IPC Lens",
                    "version": "1.0",
                    "rules": rules,
                }
            },
            "results": results,
        }],
    }


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def analyze_file(path: str):
    import kevparse
    import detect
    kf = kevparse.parse(path)
    return kf, detect.analyze(kf)


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    opts = {}
    it = iter(argv[1:])
    for a in it:
        if a.startswith("--"):
            opts[a[2:]] = next(it, True)
    if not args:
        print(__doc__)
        return 2
    path = args[0]
    kf, analysis = analyze_file(path)
    report = build_report(kf, os.path.basename(path), analysis)

    # Patch recommender: --drafter rule_based (default, offline templates)
    # | ai (LLM via IPCLENS_LLM_* env or --drafter-endpoint/--drafter-model)
    # | auto (LLM when configured, else offline). The drafter only rewrites
    # finding recommendations; findings and the verification gate are
    # untouched. A failed AI draft falls back to the rule-based text with
    # the fallback source label (see recommend.py).
    drafter = None
    if "drafter" in opts:
        try:
            timeout = float(opts.get("drafter-timeout",
                                     recommend.DEFAULT_TIMEOUT))
        except (TypeError, ValueError):
            print("error: --drafter-timeout must be a number",
                  file=sys.stderr)
            return 2
        try:
            drafter = recommend.resolve_drafter(
                opts["drafter"],
                endpoint=opts.get("drafter-endpoint"),
                model=opts.get("drafter-model"),
                timeout=timeout)
        except recommend.DrafterError as exc:
            print(f"error: --drafter: {exc}", file=sys.stderr)
            return 2
        stats = recommend.draft_recommendations(report, drafter)
        report["drafter_stats"] = stats

    vdiff = None
    if "compare" in opts:
        kf2, analysis2 = analyze_file(opts["compare"])
        after = build_report(kf2, os.path.basename(opts["compare"]),
                             analysis2)
        if "drafter" in opts:
            recommend.draft_recommendations(after, drafter)
        vdiff = verification_diff(report, after)
        report["verification_diff"] = vdiff

    if "json" in opts:
        with open(opts["json"], "w") as fh:
            json.dump(report, fh, indent=2)
    if "sarif" in opts:
        with open(opts["sarif"], "w") as fh:
            json.dump(to_sarif(report), fh, indent=2)

    text = render_text(report, vdiff)
    if "out" in opts:
        with open(opts["out"], "w") as fh:
            fh.write(text)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
