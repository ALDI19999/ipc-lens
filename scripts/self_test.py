#!/usr/bin/env python3
"""
Muse Sholeh v2.0 — Automated Self-Test Suite
Validates all 6 pillars (Otonomi, Penalaran, Verifikasi, Belajar, Kejujuran, Kecepatan Genting)
including both PASS cases and HARD-BLOCK rejection cases.
"""
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import verify_all
import heartbeat_scheduler
import rubric_roi_gate
import hitl_packet
import learn_regression
import receipt_guard
import scorecard

TESTS = []


def test(name):
    def wrap(fn):
        TESTS.append((name, fn))
        return fn
    return wrap


@test("01_verify_all_passes_valid_surface_and_solana_sig")
def _():
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        (tdir / "README.md").write_text(
            "SolPerp Radar — 85/85 tests passed. Tx: 4GiTgYRM2L8zP324kzEbpNYBkvnx4ufo74TuBtK1B8m3q9uD56cPariMX5xaFTcty3ZP5nY6kpxPGxikMfeUcuuj\n",
            encoding="utf-8",
        )
        cfg = {
            "missionName": "SelfTest Valid",
            "deadlineUtc": "2026-12-20T12:00:00Z",
            "codeFreezeUtc": "2026-12-20T10:00:00Z",
            "editFreezeUtc": "2026-12-20T11:45:00Z",
            "rollbackCommit": "8ec4ef4",
            "urls": [],
            "sync": {
                "requiredTokens": ["85/85", "4GiTgYRM2L8zP324kzEbpNYBkvnx4ufo74TuBtK1B8m3q9uD56cPariMX5xaFTcty3ZP5nY6kpxPGxikMfeUcuuj"],
                "forbiddenTokens": ["11/11"],
                "surfaces": [{"name": "README", "path": "README.md", "maxChars": 5000}],
            },
            "proofs": [
                {"name": "MainnetTx", "type": "solana_tx", "value": "4GiTgYRM2L8zP324kzEbpNYBkvnx4ufo74TuBtK1B8m3q9uD56cPariMX5xaFTcty3ZP5nY6kpxPGxikMfeUcuuj"}
            ],
        }
        cfg_p = tdir / "mission.json"
        cfg_p.write_text(json.dumps(cfg), encoding="utf-8")
        res = verify_all.verify_mission(
            cfg_p,
            ROOT / "configs/regressions.json",
            offline=True,
            now_utc=datetime(2026, 12, 20, 8, 0, tzinfo=timezone.utc),
            base_dir=tdir,
        )
        assert res["verdict"] == "GO", f"Expected GO, got {res}"
        assert len(res["receipt_sha256"]) == 16


@test("02_verify_all_blocks_bad_solana_sig_and_11_11_typo")
def _():
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        (tdir / "README.md").write_text("11/11 tests passed. TODO finish link\n", encoding="utf-8")
        cfg = {
            "missionName": "SelfTest Broken",
            "deadlineUtc": "2026-12-20T12:00:00Z",
            "rollbackCommit": "8ec4ef4",
            "urls": [],
            "sync": {
                "requiredTokens": ["85/85"],
                "forbiddenTokens": [],
                "surfaces": [{"name": "README", "path": "README.md"}],
            },
            "proofs": [
                {"name": "BitgetRawBug", "type": "solana_tx", "value": "2" * 310}
            ],
        }
        cfg_p = tdir / "mission.json"
        cfg_p.write_text(json.dumps(cfg), encoding="utf-8")
        res = verify_all.verify_mission(
            cfg_p,
            ROOT / "configs/regressions.json",
            offline=True,
            now_utc=datetime(2026, 12, 20, 8, 0, tzinfo=timezone.utc),
            base_dir=tdir,
        )
        assert res["verdict"] == "NO-GO"
        assert res["summary"]["failed"] >= 2


@test("03_rubric_roi_gate_blocks_neon_6pct_trap_and_code_freeze_edits")
def _():
    cfg = {
        "missionName": "ROI Test",
        "deadlineUtc": "2026-12-09T02:00:00Z",
        "codeFreezeUtc": "2026-12-09T00:00:00Z",
        "editFreezeUtc": "2026-12-09T01:45:00Z",
        "rollbackCommit": "8ec4ef4",
    }
    tasks = json.loads((ROOT / "configs/tasks-example.json").read_text(encoding="utf-8"))["tasks"]
    # During BUILD: T-01 and T-02 approved, T-03 (6% Neon trap) rejected
    res_build = rubric_roi_gate.evaluate_tasks(
        cfg, tasks, now_utc=datetime(2026, 12, 8, 22, 0, tzinfo=timezone.utc)
    )
    approved_ids = [t["id"] for t in res_build["approved"]]
    rejected_ids = [t["id"] for t in res_build["rejected"]]
    assert "T-01" in approved_ids and "T-02" in approved_ids
    assert "T-03" in rejected_ids

    # During CODE_FREEZE: Only docOnly risk=0 (T-01) allowed, T-02 blocked
    res_cf = rubric_roi_gate.evaluate_tasks(
        cfg, tasks, now_utc=datetime(2026, 12, 9, 0, 30, tzinfo=timezone.utc)
    )
    assert [t["id"] for t in res_cf["approved"]] == ["T-01"]


@test("04_receipt_guard_blocks_unverified_claims_and_passes_receipt_claims")
def _():
    bad = receipt_guard.audit_report("Demo sudah live dan 100% siap submit tanpa error.")
    assert not bad["ok"] and bad["violationCount"] >= 1

    good = receipt_guard.audit_report(
        "Demo live (HTTP 200, commit 8ec4ef4, 85/85 tests, receipt_sha256=ab12cd34ef567890).\n"
        "Login mobile Phantom masih [UNVERIFIED] dan menunggu tes langsung."
    )
    assert good["ok"], f"Expected PASS, got {good}"


@test("05_hitl_packet_blocks_unstaged_otp_and_passes_prestaged")
def _():
    ok_bad, _, blockers = hitl_packet.build_packet(
        {"mission": "Test", "actions": [{"action": "Masuk OTP", "expiryMinutes": 5, "preStaged": False}]},
        offline=True,
    )
    assert not ok_bad and len(blockers) == 1

    ok_good, md, blockers2 = hitl_packet.build_packet(
        {"mission": "Test", "actions": [{"action": "Tap Sign", "expiryMinutes": 5, "preStaged": True, "url": "https://example.com"}]},
        offline=True,
    )
    assert ok_good and len(blockers2) == 0 and "HUMAN-ACTION PACKET" in md


@test("06_learn_regression_persists_to_md_and_json")
def _():
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        rmd = tdir / "PREFLIGHT_RULES.md"
        rjson = tdir / "regressions.json"
        rmd.write_text("# PREFLIGHT RULES\n", encoding="utf-8")
        rjson.write_text(json.dumps({"version": "2.0", "rules": []}), encoding="utf-8")
        learn_regression.add_regression(
            "REG-999", "Belajar", "Test Guard", "Gejala tes", "Aturan tes", "BAD_TOKEN_XYZ", rmd, rjson
        )
        assert "REG-999" in rmd.read_text(encoding="utf-8")
        data = json.loads(rjson.read_text(encoding="utf-8"))
        assert len(data["rules"]) == 1 and data["rules"][0]["forbidRegex"] == "BAD_TOKEN_XYZ"


@test("07_heartbeat_scheduler_dual_timezone_and_phases")
def _():
    cfg = json.loads((ROOT / "configs/mission-crowd-call-reddit.json").read_text(encoding="utf-8"))
    s = heartbeat_scheduler.build_schedule(cfg, datetime(2026, 12, 8, 20, 51, tzinfo=timezone.utc))
    assert s["phase"] == "BUILD"
    assert "09:00 WIB" in s["deadline_wib"]
    assert s["minutes_remaining"] == 309


@test("08_scorecard_reaches_100_percent_readiness")
def _():
    sc = scorecard.compute_scorecard(ROOT, ROOT / "configs/mission-crowd-call-reddit.json")
    assert sc["currentAvg"] == 100.0, f"Expected 100.0%, got {sc}"


def main():
    passed = 0
    for name, fn in TESTS:
        try:
            fn()
            print(f"[PASS] {name}")
            passed += 1
        except Exception as e:
            print(f"[FAIL] {name}: {e}")
    print("-" * 50)
    print(f"SELF-TEST RESULT: {passed}/{len(TESTS)} PASSED")
    sys.exit(0 if passed == len(TESTS) else 1)


if __name__ == "__main__":
    main()
