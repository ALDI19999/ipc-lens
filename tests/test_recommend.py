#!/usr/bin/env python3
"""Recommender tests for IPC Lens — host-side, no QNX SDP/license/API key.

Layers:
  1. Unit tests over hand-built finding dicts in the exact shape of
     report.build_report() output: the AI drafter is exercised against a
     LOCAL stub HTTP server (no network, no key), proving parse, fallback
     on HTTP error / malformed JSON, and the explicit fallback source label.
  2. Integration over the committed genuine bench capture
     (traces/bench/inversion-fixed.kev): with --drafter auto and no LLM
     env configured, recommendations stay rule_based_offline and the
     findings are byte-identical to the rule-based run — the drafter never
     touches findings or the verification gate.

Synthetic data is used ONLY at the finding-dict level — never as fake
.kev trace evidence (project rule).

Run via:  make test-host
"""

import copy
import http.server
import json
import os
import socketserver
import sys
import threading

BASE = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(BASE, "tools"))
sys.path.insert(0, os.path.join(BASE, "src"))

import kevparse  # noqa: E402
import detect  # noqa: E402
import report as rep  # noqa: E402
import recommend as rec  # noqa: E402

TRACE = os.path.join(BASE, "traces", "bench", "inversion-fixed.kev")

failures = []


def check(name, cond, detail=""):
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}")
    if not cond:
        failures.append(name)


def _sample_finding():
    return {
        "id": "IPCLENS-PI-001",
        "kind": "priority_inversion",
        "severity": "high",
        "confidence": "high",
        "suspected_root_cause": "server channel created with "
        "_NTO_CHF_FIXED_PRIORITY",
        "causal_chain": [{"from": "client", "to": "server",
                          "state": None, "event_index": 100}],
        "participants": [{"pid": 1, "tid": 1, "role": "client_high",
                          "name": "client"},
                         {"pid": 2, "tid": 1, "role": "server",
                          "name": "server"}],
        "time_window": {"duration_cycles": 3754282185,
                        "window_records": 42},
        "fixed_priority_suspect": True,
        "client_priority": 20,
        "server_base_priority": 10,
        "server_max_priority_running": 10,
        "inheritance_observed": False,
        "recommendation": {
            "source": "rule_based_offline",
            "action": "Restore priority inheritance on the server's "
            "channel: remove _NTO_CHF_FIXED_PRIORITY from ChannelCreate().",
            "patch_diff": rep.FIXED_PRIORITY_PATCH,
            "verification_status": "unverified",
        },
    }


class _StubHandler(http.server.BaseHTTPRequestHandler):
    mode = "ok"

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        self.rfile.read(length)
        if self.mode == "http500":
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b"boom")
            return
        if self.mode == "badjson":
            payload = {"choices": [{"message": {"content": "not json {"}}]}
        elif self.mode == "noaction":
            payload = {"choices": [{"message": {"content":
                        json.dumps({"patch_diff": None})}}]}
        else:
            payload = {"choices": [{"message": {"content": json.dumps({
                "action": "Remove _NTO_CHF_FIXED_PRIORITY from the "
                "server ChannelCreate() call so priority inheritance "
                "is restored.",
                "patch_diff": rep.FIXED_PRIORITY_PATCH})}}]}
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _stub_server(mode):
    _StubHandler.mode = mode
    srv = socketserver.TCPServer(("127.0.0.1", 0), _StubHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_ai_drafter_ok():
    srv = _stub_server("ok")
    try:
        d = rec.OpenAIDrafter(
            f"http://127.0.0.1:{srv.server_address[1]}", "test-key",
            "stub-model")
        out = d.draft(_sample_finding())
        check("drafter ai: parses canned reply",
              out["source"] == "ai_drafted"
              and "FIXED_PRIORITY" in (out["patch_diff"] or "")
              and out["verification_status"] == "unverified",
              f"source={out['source']}")
        check("drafter ai: model recorded, no key leaked",
              out.get("model") == "stub-model"
              and "test-key" not in json.dumps(out))
    finally:
        srv.shutdown()


def test_ai_drafter_fallbacks():
    for mode in ("http500", "badjson", "noaction"):
        srv = _stub_server(mode)
        try:
            d = rec.OpenAIDrafter(
                f"http://127.0.0.1:{srv.server_address[1]}", "test-key",
                "stub-model")
            finding = _sample_finding()
            report = {"findings": [finding]}
            stats = rec.draft_recommendations(report, d)
            kept = finding["recommendation"]
            check(f"drafter fallback ({mode}): rule-based kept + labelled",
                  stats["fallback"] == 1 and stats["ai_drafted"] == 0
                  and kept["source"] == "ai_drafted_fallback_rule_based"
                  and kept["patch_diff"] == rep.FIXED_PRIORITY_PATCH,
                  f"stats={stats} source={kept['source']}")
        finally:
            srv.shutdown()


def test_resolve_modes():
    env = {"IPCLENS_LLM_BASE_URL": "", "IPCLENS_LLM_API_KEY": "",
           "IPCLENS_LLM_MODEL": ""}
    old = {k: os.environ.get(k) for k in env}
    try:
        for k, v in env.items():
            os.environ[k] = v
        check("resolve: rule_based -> None",
              rec.resolve_drafter("rule_based") is None)
        check("resolve: auto without env -> None",
              rec.resolve_drafter("auto") is None)
        raised = False
        try:
            rec.resolve_drafter("ai")
        except rec.DrafterError as exc:
            raised = "IPCLENS_LLM_BASE_URL" in str(exc)
        check("resolve: ai without env raises with guidance", raised)
        raised = False
        try:
            rec.resolve_drafter("bogus")
        except rec.DrafterError:
            raised = True
        check("resolve: unknown mode raises", raised)
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_prompt_grounding():
    system, user = rec.build_draft_prompt(_sample_finding())
    check("prompt: forbids invented values",
          "Never invent" in system and "patch_diff" in system)
    check("prompt: carries measured evidence",
          "3754282185" in user and "_NTO_CHF_FIXED_PRIORITY" in user
          and "rule_based_action" in user)


def test_integration_no_env():
    old = {k: os.environ.get(k) for k in
           ("IPCLENS_LLM_BASE_URL", "IPCLENS_LLM_API_KEY",
            "IPCLENS_LLM_MODEL")}
    try:
        for k in old:
            os.environ.pop(k, None)
        kf = kevparse.parse(TRACE)
        r_rule = rep.build_report(kf, "inversion-fixed.kev",
                                  detect.analyze(kf))
        kf2 = kevparse.parse(TRACE)
        r_auto = rep.build_report(kf2, "inversion-fixed.kev",
                                  detect.analyze(kf2))
        drafter = rec.resolve_drafter("auto")
        stats = rec.draft_recommendations(r_auto, drafter)
        check("integration: auto without env -> no drafter",
              drafter is None and stats["rule_based"] >= 1,
              f"stats={stats}")
        check("integration: findings identical to rule-based run",
              r_auto["findings"] == r_rule["findings"]
              and r_auto["summary"] == r_rule["summary"])
        check("integration: bench inversion finding present",
              any(f["kind"] == "priority_inversion"
                  for f in r_auto["findings"]),
              f"findings={len(r_auto['findings'])}")
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_drafter_never_touches_findings():
    srv = _stub_server("ok")
    try:
        d = rec.OpenAIDrafter(
            f"http://127.0.0.1:{srv.server_address[1]}", "test-key",
            "stub-model")
        finding = _sample_finding()
        before = copy.deepcopy(finding)
        report = {"findings": [finding]}
        rec.draft_recommendations(report, d)
        before.pop("recommendation")
        after = copy.deepcopy(finding)
        after.pop("recommendation")
        check("drafter: finding body untouched, only recommendation",
              before == after)
    finally:
        srv.shutdown()


def main():
    test_ai_drafter_ok()
    test_ai_drafter_fallbacks()
    test_resolve_modes()
    test_prompt_grounding()
    test_integration_no_env()
    test_drafter_never_touches_findings()
    print()
    if failures:
        print(f"RECOMMEND TESTS: {len(failures)} FAILURE(S): {failures}")
        return 1
    print("RECOMMEND TESTS: ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
