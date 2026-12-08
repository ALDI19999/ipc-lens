#!/usr/bin/env python3
"""
Muse Sholeh v2.0 — Rubric-First ROI Gate (Penalaran 60% -> 100%)
Filters candidate tasks before coding. Blocks low-ROI distractions, missing rollback commits,
and risky code edits during CODE_FREEZE / EDIT_FREEZE.
"""
import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path


def parse_utc(iso_str: str) -> datetime:
    return datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(timezone.utc)


def get_phase(cfg: dict, now_utc: datetime) -> str:
    deadline = parse_utc(cfg["deadlineUtc"])
    code_freeze = parse_utc(cfg.get("codeFreezeUtc") or (deadline - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ"))
    edit_freeze = parse_utc(cfg.get("editFreezeUtc") or (deadline - timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ"))
    if now_utc >= deadline:
        return "CLOSED"
    if now_utc >= edit_freeze:
        return "EDIT_FREEZE"
    if now_utc >= code_freeze:
        return "CODE_FREEZE"
    return "BUILD"


def evaluate_tasks(cfg: dict, tasks: list, now_utc: datetime | None = None, min_roi: float = 2.0, max_tasks: int = 3) -> dict:
    now = now_utc or datetime.now(timezone.utc)
    phase = get_phase(cfg, now)
    weights = cfg.get("rubricWeights", {})
    rollback_default = str(cfg.get("rollbackCommit", "")).strip()

    approved = []
    rejected = []

    for t in tasks:
        tid = t.get("id", "TASK")
        title = t.get("title", "")
        cat = t.get("rubricCategory", "general")
        weight = float(t.get("rubricWeight", weights.get(cat, 0.25)))
        impact = float(t.get("judgeImpact", 0))
        risk = float(t.get("regressionRisk", 5))
        hours = max(float(t.get("effortHours", 1.0)), 0.25)
        win_lift = float(t.get("winLiftPct", 15))
        doc_only = bool(t.get("docOnly", False))
        rollback = str(t.get("rollbackCommit") or rollback_default).strip()

        roi = round((impact * weight * 10.0) / ((risk + 0.5) * hours), 2)
        reasons = []

        if phase == "CLOSED":
            reasons.append("Misi sudah CLOSED (melewati deadline)")
        elif phase == "EDIT_FREEZE":
            reasons.append("EDIT_FREEZE aktif — seluruh edit diblokir")
        elif phase == "CODE_FREEZE" and (not doc_only or risk > 0):
            reasons.append("CODE_FREEZE aktif — hanya tugas docOnly dengan regressionRisk=0 yang boleh lewat")

        if not rollback or rollback.startswith("TODO"):
            reasons.append("rollbackCommit wajib dikunci sebelum eksekusi")

        if win_lift <= 10 and risk >= 4:
            reasons.append(f"Distraksi ROI rendah (winLift={win_lift}% <= 10% dengan risk={risk} >= 4)")

        if roi < min_roi:
            reasons.append(f"Skor ROI terlalu rendah ({roi} < batas minimal {min_roi})")

        entry = {
            "id": tid,
            "title": title,
            "rubricCategory": cat,
            "roiScore": roi,
            "judgeImpact": impact,
            "regressionRisk": risk,
            "winLiftPct": win_lift,
            "effortHours": hours,
            "docOnly": doc_only,
            "rollbackCommit": rollback,
        }
        if reasons:
            entry["reasons"] = reasons
            rejected.append(entry)
        else:
            approved.append(entry)

    approved.sort(key=lambda x: (-x["roiScore"], x["regressionRisk"]))
    if len(approved) > max_tasks:
        overflow = approved[max_tasks:]
        approved = approved[:max_tasks]
        for o in overflow:
            o["reasons"] = [f"Melebihi batas disiplin Top-{max_tasks} per siklus"]
            rejected.append(o)

    return {
        "mission": cfg.get("missionName", "Unnamed"),
        "phase": phase,
        "minRoi": min_roi,
        "maxTasks": max_tasks,
        "approved": approved,
        "rejected": rejected,
    }


def main():
    parser = argparse.ArgumentParser(description="Muse Sholeh v2.0 Rubric ROI Gate")
    parser.add_argument("--config", required=True, help="Path ke mission-config.json")
    parser.add_argument("--tasks", required=True, help="Path ke daftar kandidat tugas JSON")
    parser.add_argument("--min-roi", type=float, default=2.0, help="Skor ROI minimal untuk lulus")
    parser.add_argument("--max-tasks", type=int, default=3, help="Maksimal tugas disetujui per siklus")
    parser.add_argument("--out", default="receipts/last-roi-gate.json", help="Output JSON keputusan gate")
    args = parser.parse_args()

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    tasks_data = json.loads(Path(args.tasks).read_text(encoding="utf-8"))
    tasks = tasks_data.get("tasks", tasks_data) if isinstance(tasks_data, dict) else tasks_data

    res = evaluate_tasks(cfg, tasks, min_roi=args.min_roi, max_tasks=args.max_tasks)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print("=" * 70)
    print(f"RUBRIC ROI GATE | {res['mission']} | Fase: {res['phase']}")
    print("-" * 70)
    print(f"DISETUJUI ({len(res['approved'])}/{res['maxTasks']} max):")
    for a in res["approved"]:
        print(f"  [APPROVE] {a['id']} | ROI={a['roiScore']} | Risk={a['regressionRisk']} | {a['title']}")
    print(f"DITOLAK ({len(res['rejected'])}):")
    for r in res["rejected"]:
        print(f"  [REJECT ] {r['id']} | ROI={r['roiScore']} | {r['title']} -> {'; '.join(r['reasons'])}")
    print("=" * 70)
    sys.exit(0 if res["approved"] else 1)


if __name__ == "__main__":
    main()
