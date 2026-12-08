#!/usr/bin/env python3
"""
Muse Sholeh v2.0 — Proactive Deadline Heartbeat Scheduler (Otonomi 45% -> 100%)
Computes exact UTC + WIB milestones (T-24h, T-6h, T-2h Code Freeze, T-30m, T-15m Edit Freeze)
and supports --status, --crontab, and --watch autonomous execution.
"""
import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

WIB = timezone(timedelta(hours=7))

MILESTONES = [
    ("T-24h", 24 * 60, "Audit rubrik, live incognito check, siapkan Plan B distribusi"),
    ("T-6h", 6 * 60, "Selesaikan Top-3 ROI fixes, siapkan HITL packet (login/sign)"),
    ("T-2h", 2 * 60, "HARD CODE FREEZE — kunci kode inti, jalankan verify_all.py"),
    ("T-30m", 30, "Simulasi juri penuh incognito + cross-surface sync check"),
    ("T-15m", 15, "HARD EDIT FREEZE — kunci total repo/form/video, pre-stage OTP/submit"),
    ("T-0", 0, "DEADLINE TUTUP — verifikasi arsip status Submitted"),
]


def parse_utc(iso_str: str) -> datetime:
    return datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(timezone.utc)


def build_schedule(cfg: dict, now_utc: datetime) -> dict:
    deadline = parse_utc(cfg["deadlineUtc"])
    mins_left = int((deadline - now_utc).total_seconds() // 60)
    rows = []
    next_trigger = None
    for code, offset_min, action in MILESTONES:
        ts = deadline - timedelta(minutes=offset_min)
        state = "PASSED" if now_utc >= ts else "UPCOMING"
        if state == "UPCOMING" and next_trigger is None:
            next_trigger = code
        rows.append({
            "milestone": code,
            "utc": ts.strftime("%Y-%m-%d %H:%M UTC"),
            "wib": ts.astimezone(WIB).strftime("%Y-%m-%d %H:%M WIB"),
            "state": state,
            "action": action,
            "cron_utc": f"{ts.minute} {ts.hour} {ts.day} {ts.month} *",
        })
    if mins_left <= 0:
        phase = "CLOSED"
    elif mins_left <= 15:
        phase = "EDIT_FREEZE"
    elif mins_left <= 120:
        phase = "CODE_FREEZE"
    else:
        phase = "BUILD"
    return {
        "mission": cfg.get("missionName", "Unnamed Mission"),
        "now_utc": now_utc.strftime("%Y-%m-%d %H:%M:%S UTC"),
        "now_wib": now_utc.astimezone(WIB).strftime("%Y-%m-%d %H:%M:%S WIB"),
        "deadline_wib": deadline.astimezone(WIB).strftime("%Y-%m-%d %H:%M WIB"),
        "deadline_utc": deadline.strftime("%Y-%m-%d %H:%M UTC"),
        "minutes_remaining": mins_left,
        "phase": phase,
        "next_milestone": next_trigger or "DONE",
        "milestones": rows,
    }


def main():
    parser = argparse.ArgumentParser(description="Muse Sholeh v2.0 Heartbeat Scheduler")
    parser.add_argument("--config", required=True, help="Path ke mission-config.json")
    parser.add_argument("--status", action="store_true", help="Tampilkan jadwal & fase saat ini")
    parser.add_argument("--crontab", action="store_true", help="Cetak baris crontab otomatis (UTC)")
    parser.add_argument("--watch", action="store_true", help="Jalankan daemon proaktif yang memicu verify_all.py")
    parser.add_argument("--interval", type=int, default=60, help="Interval cek watch (detik)")
    args = parser.parse_args()

    cfg_path = Path(args.config).resolve()
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc)
    sched = build_schedule(cfg, now)

    if args.crontab:
        verify_script = Path(__file__).resolve().parent / "verify_all.py"
        print(f"# Muse Sholeh v2.0 Autonomous Heartbeat Crontab (UTC) — {sched['mission']}")
        for m in sched["milestones"]:
            if m["milestone"] != "T-0":
                print(
                    f"{m['cron_utc']} /usr/bin/env python3 {verify_script} "
                    f"--config {cfg_path} >> receipts/heartbeat.log 2>&1 "
                    f"# {m['milestone']} ({m['wib']})"
                )
        return

    if args.watch:
        fired = set()
        verify_script = Path(__file__).resolve().parent / "verify_all.py"
        print(f"[WATCH] Heartbeat aktif untuk {sched['mission']} (interval {args.interval}s)")
        while True:
            cur = datetime.now(timezone.utc)
            s = build_schedule(cfg, cur)
            for m in s["milestones"]:
                if m["state"] == "PASSED" and m["milestone"] not in fired:
                    fired.add(m["milestone"])
                    print(f"[TRIGGER {m['milestone']}] {s['now_wib']} -> Menjalankan verify_all.py...")
                    subprocess.run([sys.executable, str(verify_script), "--config", str(cfg_path)])
            if s["phase"] == "CLOSED":
                print("[WATCH] Deadline tercapai. Daemon berhenti bersih.")
                break
            time.sleep(args.interval)
        return

    # Default: --status
    print("=" * 72)
    print(f"HEARTBEAT SCHEDULER | {sched['mission']}")
    print(f"Sekarang : {sched['now_wib']} ({sched['now_utc']})")
    print(f"Deadline : {sched['deadline_wib']} ({sched['deadline_utc']})")
    print(f"Fase     : {sched['phase']} | Sisa: {sched['minutes_remaining']} menit | Next: {sched['next_milestone']}")
    print("-" * 72)
    for m in sched["milestones"]:
        print(f"[{m['state']:8}] {m['milestone']:6} | {m['wib']} | {m['action']}")
    print("=" * 72)


if __name__ == "__main__":
    main()
