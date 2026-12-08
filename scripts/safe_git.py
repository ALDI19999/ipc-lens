#!/usr/bin/env python3
"""safe_git.py — pengganti .git/hooks yang dikarantina VM (REG-013).
Menjalankan logika pre-commit (Code Freeze T-2h / Edit Freeze T-15m) dan
pre-push (Receipt GO < 30 menit) sebelum memanggil git asli.
Pakai: python3 scripts/safe_git.py [--config configs/mission-*.json] commit|push [args git...]
"""
import json, subprocess, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def phase(cfg):
    dl = datetime.fromisoformat(cfg["deadlineUtc"].replace("Z", "+00:00"))
    cf = datetime.fromisoformat((cfg.get("codeFreezeUtc") or (dl - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")).replace("Z", "+00:00"))
    ef = datetime.fromisoformat((cfg.get("editFreezeUtc") or (dl - timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ")).replace("Z", "+00:00"))
    now = datetime.now(timezone.utc)
    if now >= dl: return "CLOSED"
    if now >= ef: return "EDIT_FREEZE"
    if now >= cf: return "CODE_FREEZE"
    return "BUILD"

def main():
    args = sys.argv[1:]
    cfg_path = ROOT / "configs/mission-crowd-call-reddit.json"
    if args[:1] == ["--config"]:
        cfg_path = Path(args[1]); args = args[2:]
    if not args or args[0] not in ("commit", "push"):
        print("usage: safe_git.py [--config <mission.json>] commit|push [git args...]"); return 2
    cmd, rest = args[0], args[1:]
    cfg = json.loads(cfg_path.read_text()) if cfg_path.exists() else {}
    if cmd == "commit" and cfg:
        ph = phase(cfg)
        if ph in ("EDIT_FREEZE", "CLOSED"):
            print(f"[SAFE_GIT BLOCK] Fase {ph}: seluruh commit diblokir."); return 1
        if ph == "CODE_FREEZE":
            staged = subprocess.run(["git", "diff", "--cached", "--name-only"],
                                    capture_output=True, text=True).stdout.splitlines()
            code = [f for f in staged if not f.endswith((".md", ".txt"))]
            if code:
                print(f"[SAFE_GIT BLOCK] CODE_FREEZE: file kode ter-stage {code}"); return 1
        print(f"[SAFE_GIT PASS] pre-commit fase {ph}")
    if cmd == "push":
        receipt = ROOT / "receipts/last-verify-receipt.json"
        if not receipt.exists():
            print("[SAFE_GIT BLOCK] Receipt tidak ditemukan."); return 1
        r = json.loads(receipt.read_text())
        if r.get("verdict") != "GO":
            print(f"[SAFE_GIT BLOCK] Verdict {r.get('verdict')} wajib GO."); return 1
        ts = datetime.fromisoformat(r["timestamp_utc_iso"].replace("Z", "+00:00"))
        age = (datetime.now(timezone.utc) - ts).total_seconds() / 60
        if age > 30:
            print(f"[SAFE_GIT BLOCK] Receipt kedaluwarsa {age:.1f} menit > 30."); return 1
        print(f"[SAFE_GIT PASS] pre-push receipt GO {r.get('receipt_sha256')} umur {age:.1f}m")
    return subprocess.run(["git", cmd] + rest).returncode

if __name__ == "__main__":
    sys.exit(main())
