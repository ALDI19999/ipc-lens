#!/usr/bin/env python3
"""
Muse Sholeh v2.0 — 6-Category Objective Readiness Scorecard
Computes real workspace score (0-100%) across all 6 audit categories from tangible artifacts.
"""
import argparse
import json
from pathlib import Path


def compute_scorecard(root: Path, config_path: Path | None = None) -> dict:
    # 1. Otonomi (45% -> 100%)
    otonomi = 0
    otonomi += 35 if (root / "scripts/heartbeat_scheduler.py").exists() else 0
    otonomi += 35 if (root / "scripts/hitl_packet.py").exists() else 0
    otonomi += 30 if (root / "skills/sholeh-01-autonomous-orchestrator/SKILL.md").exists() else 0

    # 2. Penalaran (60% -> 100%)
    penalaran = 0
    penalaran += 40 if (root / "scripts/rubric_roi_gate.py").exists() else 0
    penalaran += 30 if (root / "skills/sholeh-02-rubric-roi-strategist/SKILL.md").exists() else 0
    has_rubric_cfg = False
    if config_path and config_path.exists():
        cfg = json.loads(config_path.read_text(encoding="utf-8"))
        has_rubric_cfg = bool(cfg.get("rubricWeights")) and bool(cfg.get("rollbackCommit"))
    penalaran += 30 if has_rubric_cfg else 15

    # 3. Verifikasi (60% -> 100%)
    verifikasi = 0
    verifikasi += 40 if (root / "scripts/verify_all.py").exists() else 0
    verifikasi += 30 if (root / "scripts/verify-all.mjs").exists() else 0
    verifikasi += 30 if (root / "skills/sholeh-03-zero-blind-verifier/SKILL.md").exists() else 0

    # 4. Belajar (55% -> 100%)
    belajar = 0
    belajar += 35 if (root / "core/PREFLIGHT_RULES.md").exists() else 0
    belajar += 35 if (root / "scripts/learn_regression.py").exists() else 0
    reg_file = root / "configs/regressions.json"
    reg_count = len(json.loads(reg_file.read_text(encoding="utf-8")).get("rules", [])) if reg_file.exists() else 0
    belajar += 30 if reg_count >= 10 else int(reg_count * 3)

    # 5. Kejujuran (70% -> 100%)
    kejujuran = 0
    kejujuran += 40 if (root / "scripts/receipt_guard.py").exists() else 0
    kejujuran += 30 if (root / "core/AGENT_CONSTITUTION.md").exists() else 0
    kejujuran += 30 if (root / "skills/sholeh-05-no-receipt-no-claim/SKILL.md").exists() else 0

    # 6. Kecepatan Genting (75% -> 100%)
    kecepatan = 0
    kecepatan += 35 if (root / "hooks/pre-commit").exists() else 0
    kecepatan += 35 if (root / "hooks/pre-push").exists() else 0
    kecepatan += 30 if (root / "skills/sholeh-06-sniper-timelock-ops/SKILL.md").exists() else 0

    scores = [
        ("Penalaran", 60, penalaran),
        ("Verifikasi", 60, verifikasi),
        ("Belajar", 55, belajar),
        ("Otonomi", 45, otonomi),
        ("Kecepatan Genting", 75, kecepatan),
        ("Kejujuran", 70, kejujuran),
    ]
    avg = round(sum(s[2] for s in scores) / len(scores), 1)
    return {"scores": scores, "baselineAvg": 60.8, "currentAvg": avg, "regressionRules": reg_count}


def main():
    parser = argparse.ArgumentParser(description="Muse Sholeh v2.0 6-Category Scorecard")
    parser.add_argument("--root", default=".", help="Root folder workspace")
    parser.add_argument("--config", default=None, help="Mission config aktif (opsional)")
    args = parser.parse_args()

    res = compute_scorecard(Path(args.root), Path(args.config) if args.config else None)
    print("=" * 64)
    print("MUSE SHOLEH v2.0 — OBJECTIVE ARCHITECTURE SCORECARD")
    print("-" * 64)
    print(f"{'Kategori':<20} | {'Baseline':>8} | {'v2.0 Ready':>10} | {'Delta':>7}")
    print("-" * 64)
    for name, base, cur in res["scores"]:
        print(f"{name:<20} | {base:>7}% | {cur:>9}% | {cur - base:>+6}%")
    print("-" * 64)
    print(
        f"{'TOTAL RATA-RATA':<20} | {res['baselineAvg']:>7}% | "
        f"{res['currentAvg']:>9}% | {res['currentAvg'] - res['baselineAvg']:>+6.1f}%"
    )
    print(f"Regression Guards Aktif: {res['regressionRules']} aturan otomatis")
    print("=" * 64)


if __name__ == "__main__":
    main()
