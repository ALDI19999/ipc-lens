#!/usr/bin/env python3
"""Report tests for IPC Lens — host-side, no QNX SDP/license/API key.

Layers:
  1. Integration over the committed genuine capture (traces/first.kev):
     the report must carry the parser's exact validation numbers
     (19,578 records, BUFFER cross-check sum 19,578, EOF aligned,
     0 invalid classes) and stay silent (0 findings) on a healthy
     capture.
  2. Unit tests over hand-built *analysis dicts* in the exact shape of
     detect.analyze() output: finding conversion to the design §5.2
     schema, clock-skew honesty (durations null, never invented),
     SARIF 2.1.0 structure, and the §6 verification-diff gate.

Synthetic data is used ONLY at the analysis-dict level — never as
fake .kev trace evidence (project rule).

Run via:  make test-host
"""

import json
import os
import sys

BASE = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(BASE, "tools"))
sys.path.insert(0, os.path.join(BASE, "src"))

import kevparse  # noqa: E402
import detect  # noqa: E402
import report as rep  # noqa: E402

TRACE = os.path.join(BASE, "traces", "first.kev")

failures = []


def check(name, cond, detail=""):
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}")
    if not cond:
        failures.append(name)


# ---------------------------------------------------------------------------
# 1. Integration — genuine capture
# ---------------------------------------------------------------------------
def test_integration():
    kf = kevparse.parse(TRACE)
    r = rep.build_report(kf, "first.kev", detect.analyze(kf))
    check("report: schema_version 1.0", r["schema_version"] == "1.0")
    v = r["validation"]
    check("report: validation numbers exact",
          v["event_count_walked"] == 19578
          and v["buffer_num_events_sum"] == 19578
          and v["buffer_crosscheck_ok"] is True
          and v["eof_aligned"] is True
          and v["invalid_class_count"] == 0,
          f"(got {v})")
    m = r["trace_meta"]
    check("report: trace_meta from header",
          m["sys_release"] == "8.0.0" and m["cpu_num"] == 2
          and m["cycles_per_sec"] == 1493160108
          and m["timing_caveat"] == "offline_kernel_cycles_qemu_tcg",
          f"(got {m})")
    check("report: healthy capture has 0 findings",
          r["findings"] == [] and r["summary"]["findings_total"] == 0
          and r["summary"]["by_kind"]["ipc_deadlock"] == 0
          and r["summary"]["by_kind"]["priority_inversion"] == 0)
    check("report: edges summary matches detector stage",
          r["edges"]["total"] == 155 and r["edges"]["closed"] == 154
          and r["edges"]["server_resolved"] == 155
          and r["edges"]["server_resolved_backward"] == 3
          and r["edges"]["unmatched_closers"] == 1,
          f"(got {r['edges']})")
    check("report: JSON round-trip identical",
          json.loads(json.dumps(r)) == r)
    text = rep.render_text(r)
    check("report: text has all 4 design sections",
          all(s in text for s in ("[1] Trace & validation",
                                  "[2] Findings summary",
                                  "[3] Causal chains",
                                  "[4] Recommendations & verification")))
    check("report: text carries file + record count + silence",
          "first.kev" in text and "19578" in text
          and "detectors silent" in text)
    s = rep.to_sarif(r)
    check("report: SARIF of healthy capture has 0 results",
          s["version"] == "2.1.0" and s["runs"][0]["results"] == []
          and json.loads(json.dumps(s)) == s)


# ---------------------------------------------------------------------------
# 2. Unit — synthetic analysis dicts (detect.analyze output shape)
# ---------------------------------------------------------------------------
def fake_analysis(deadlocks=(), inversions=()):
    return {
        "edges": 7,
        "edges_closed": 5,
        "edges_server_resolved": 6,
        "unmatched_closers": 0,
        "deadlocks": list(deadlocks),
        "inversions": list(inversions),
        "inversion_stats": {"examined": 6, "skipped_no_server_thread": 1,
                            "skipped_no_client_priority": 0,
                            "skipped_too_short": 0},
        "aps": {"type": "aps_anomalies", "status": "not_present",
                "reason": "test", "census": {"APS_BNKR": 0},
                "system_events_total": 0, "aps_events_total": 0,
                "findings": []},
    }


def fake_deadlock(skew=False, level="thread"):
    return {
        "type": "deadlock",
        "level": level,
        "note": ("Cycle closed at process level: at least one leg's "
                 "server thread is not identifiable from the trace."
                 if level == "process" else
                 "Cycle closed entirely between resolved threads."),
        "threads": [[1, 1], [2, 1]],
        "thread_names": ["proc_a", "proc_b"],
        "edges": [
            {"client": [1, 1], "server": [2, 1], "server_resolved": True,
             "kind": "REPLY", "start_index": 10},
            {"client": [2, 1], "server": [1, None],
             "server_resolved": False, "kind": "SEND", "start_index": 20},
        ],
        "overlap_records": 30,
        "overlap_cycles": None if skew else 300,
        "overlap_seconds": None if skew else 0.3,
        "clock_skew": skew,
        "unresolved_at_eof": True,
    }


def fake_inversion(skew=False):
    return {
        "type": "priority_inversion",
        "client": [3, 1], "client_name": "emergency_stop",
        "server": [4, 1], "server_name": "valve_server",
        "mediums": [{"thread": [5, 1], "priority": 20,
                     "running_records": 900, "name": "hog"}],
        "client_priority": 30,
        "server_base_priority": 10,
        "server_max_priority_running": 10,
        "inheritance_observed": False,
        "window_records": 1000,
        "window_cycles": None if skew else 5000,
        "window_seconds": None if skew else 0.005,
        "clock_skew": skew,
        "start_index": 100,
        "end_index": 1100,
        "fixed_priority_suspect": True,
        "note": "Server never ran at the client's priority.",
    }


class FakeKf:
    """Minimal KevFile stand-in for build_report (header + events)."""

    class header:
        fields = {"TRACE_SYS_RELEASE": "8.0.0", "TRACE_CPU_NUM": "2",
                  "TRACE_CYCLES_PER_SEC": "1000"}
        cycles_per_sec = 1000

    events = []
    buffer_events_total = 0
    buffer_crosscheck_ok = True
    walk_ends_at_eof = True


def test_conversion():
    r = rep.build_report(FakeKf(), "bench.kev",
                         fake_analysis([fake_deadlock()],
                                       [fake_inversion()]))
    check("convert: 2 findings, unique ids",
          [f["id"] for f in r["findings"]]
          == ["IPCLENS-DL-001", "IPCLENS-PI-001"],
          f"(got {[f['id'] for f in r['findings']]})")
    dl, pi = r["findings"]
    check("convert: deadlock kind/severity/roles",
          dl["kind"] == "ipc_deadlock" and dl["severity"] == "critical"
          and [p["role"] for p in dl["participants"]]
          == ["cycle_member", "cycle_member"])
    check("convert: deadlock causal chain strings",
          [(c["from"], c["to"], c["state"]) for c in dl["causal_chain"]]
          == [("1:1", "2:1", "REPLY-blocked"),
              ("2:1", "1:*", "SEND-blocked")],
          f"(got {dl['causal_chain']})")
    check("convert: deadlock evidence indices",
          dl["evidence_event_indices"] == [10, 20])
    check("convert: thread-level deadlock labelled, confidence high",
          dl["cycle_level"] == "thread" and dl["confidence"] == "high")
    rp = rep.build_report(FakeKf(), "bench.kev",
                          fake_analysis([fake_deadlock(level="process")]))
    dp = rp["findings"][0]
    check("convert: process-level deadlock labelled, confidence medium",
          dp["cycle_level"] == "process" and dp["confidence"] == "medium"
          and "Cycle level: process" in dp["suspected_root_cause"],
          f"(got level={dp['cycle_level']}, conf={dp['confidence']})")
    check("convert: process level visible in text rendering",
          "cycle_level=process" in rep.render_text(rp))
    check("convert: inversion participants + priorities",
          [p["role"] for p in pi["participants"]]
          == ["client_high", "server", "hog_medium"]
          and pi["client_priority"] == 30
          and pi["server_base_priority"] == 10
          and pi["inheritance_observed"] is False)
    rec = pi["recommendation"]
    check("convert: inversion rule-based patch template",
          rec["source"] == "rule_based_offline"
          and rec["patch_diff"] is not None
          and "_NTO_CHF_FIXED_PRIORITY" in rec["patch_diff"]
          and rec["verification_status"] == "unverified")
    check("convert: blocking cycles summed from measurable findings",
          r["summary"]["blocking_cycles_total"] == 300 + 5000,
          f"(got {r['summary']['blocking_cycles_total']})")
    check("convert: JSON round-trip identical",
          json.loads(json.dumps(r)) == r)
    text = rep.render_text(r)
    check("convert: text renders chains + patch + names",
          "1:1 -> 2:1" in text and "emergency_stop" in text
          and "ChannelCreate(0)" in text)
    s = rep.to_sarif(r)
    check("convert: SARIF structure + 2 results",
          s["version"] == "2.1.0"
          and len(s["runs"][0]["results"]) == 2
          and {x["ruleId"] for x in s["runs"][0]["results"]}
          == {"IPCLENS/deadlock", "IPCLENS/priority-inversion"}
          and json.loads(json.dumps(s)) == s)


def test_skew_honesty():
    r = rep.build_report(FakeKf(), "skew.kev",
                         fake_analysis([fake_deadlock(skew=True)],
                                       [fake_inversion(skew=True)]))
    dl, pi = r["findings"]
    check("skew: durations null, never invented",
          dl["time_window"]["duration_cycles"] is None
          and dl["time_window"]["duration_sec_est"] is None
          and pi["time_window"]["duration_cycles"] is None
          and r["summary"]["blocking_cycles_total"] == 0)
    check("skew: inversion confidence drops to medium",
          pi["confidence"] == "medium" and dl["confidence"] == "high")
    text = rep.render_text(r)
    check("skew: text states clock skew explicitly",
          "clock skew" in text)


def test_verification_diff():
    before = rep.build_report(FakeKf(), "before.kev",
                              fake_analysis([], [fake_inversion()]))
    after = rep.build_report(FakeKf(), "after.kev", fake_analysis())
    vd = rep.verification_diff(before, after)
    check("vdiff: resolved when findings gone + blocking down",
          vd["findings_resolved"] is True
          and vd["blocking_cycles_before"] == 5000
          and vd["blocking_cycles_after"] == 0
          and vd["finding_kinds_resolved"] == ["priority_inversion"])
    still = rep.build_report(FakeKf(), "after2.kev",
                             fake_analysis([], [fake_inversion()]))
    vd2 = rep.verification_diff(before, still)
    check("vdiff: not resolved while finding persists",
          vd2["findings_resolved"] is False)
    text = rep.render_text(before, vd)
    check("vdiff: text section renders verdict",
          "Verification diff" in text and "findings resolved: YES" in text)


def main():
    test_integration()
    test_conversion()
    test_skew_honesty()
    test_verification_diff()
    print()
    if failures:
        print(f"REPORT TESTS: {len(failures)} FAILURE(S): {failures}")
        return 1
    print("REPORT TESTS: ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
