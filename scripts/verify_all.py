#!/usr/bin/env python3
"""
Muse Sholeh v2.0 — Master Cross-Surface Verification Engine (Zero-Dependency Python 3)
Enforces: Verifikasi (60% -> 100%), Kejujuran (Receipt SHA-256), Belajar (Regressions), Time-Lock.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

WIB = timezone(timedelta(hours=7))
BASE58_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{80,96}$")
EVM_TX_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
BAD_BODY_SIGNATURES = [
    "DEPLOYMENT_PAUSED",
    "503 Service Unavailable",
    "Application error: a client-side exception",
    "This page could not be found",
    "FUNCTION_INVOCATION_FAILED",
]


def parse_utc(iso_str: str) -> datetime:
    if not iso_str.endswith("Z"):
        raise ValueError(f"Timestamp wajib format UTC ISO-8601 berakhiran 'Z': {iso_str}")
    return datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(timezone.utc)


def fmt_dual(dt_utc: datetime) -> dict:
    return {
        "utc": dt_utc.strftime("%Y-%m-%d %H:%M:%S UTC"),
        "wib": dt_utc.astimezone(WIB).strftime("%Y-%m-%d %H:%M:%S WIB"),
    }


def get_git_head() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        return out or "NO_GIT"
    except Exception:
        return "NO_GIT"


def _curl_fallback(url, timeout):
    """Devpost/Cloudflare memblokir fingerprint urllib (403) padahal curl 200.
    Fallback ini hanya mengganti transport, bukan menurunkan expectedStatus."""
    try:
        out = subprocess.check_output(
            ["curl","-sL","--max-time",str(timeout),"-A","Mozilla/5.0",
             "-w","\n%{http_code}",url],
            text=True, stderr=subprocess.DEVNULL)
        body, _, code = out.rpartition("\n")
        return int(code), body[:32768]
    except Exception:
        return None, ""


def check_url(item: dict, timeout: int = 12) -> dict:
    name = item.get("name", item["url"])
    url = item["url"]
    expected = int(item.get("expectedStatus", 200))
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "MuseSholeh-Verifier/2.0 (Incognito-Check)",
            "Cache-Control": "no-cache",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = resp.getcode()
            body = resp.read(32768).decode("utf-8", errors="ignore")
            bad_hits = [sig for sig in BAD_BODY_SIGNATURES if sig.lower() in body.lower()]
            for custom_bad in item.get("forbiddenBody", []):
                if custom_bad.lower() in body.lower():
                    bad_hits.append(custom_bad)
            missing_body = [
                req_txt for req_txt in item.get("requiredBody", [])
                if req_txt.lower() not in body.lower()
            ]
            ok = (status == expected) and (not bad_hits) and (not missing_body)
            detail = f"HTTP {status}"
            if bad_hits:
                detail += f" | BAD_BODY: {', '.join(bad_hits)}"
            if missing_body:
                detail += f" | MISSING_BODY: {', '.join(missing_body)}"
            return {"name": f"URL:{name}", "ok": ok, "detail": detail, "url": url}
    except Exception as e:
        status, body = _curl_fallback(url, timeout)
        if status is not None:
            bad_hits = [sig for sig in BAD_BODY_SIGNATURES if sig.lower() in body.lower()]
            ok = (status == expected) and (not bad_hits)
            return {"name": f"URL:{name}", "ok": ok,
                    "detail": f"HTTP {status} (curl fallback, urllib: {e})", "url": url}
        return {"name": f"URL:{name}", "ok": False, "detail": f"ERROR: {e}", "url": url}


def check_proof_format(proof: dict) -> dict:
    ptype = proof.get("type", "url")
    val = str(proof.get("value", "")).strip()
    label = proof.get("name", ptype)
    if not val or val.startswith("TODO") or "<" in val:
        return {"name": f"PROOF:{label}", "ok": False, "detail": f"Belum terisi / placeholder: '{val}'"}
    if ptype == "solana_tx":
        ok = bool(BASE58_RE.match(val))
        return {
            "name": f"PROOF:{label}",
            "ok": ok,
            "detail": f"len={len(val)} base58_valid={ok} (wajib 80-96 char base58)",
        }
    if ptype == "evm_tx":
        ok = bool(EVM_TX_RE.match(val))
        return {"name": f"PROOF:{label}", "ok": ok, "detail": f"len={len(val)} evm_tx_valid={ok}"}
    if ptype == "url":
        ok = val.startswith("https://")
        return {"name": f"PROOF:{label}", "ok": ok, "detail": f"https_valid={ok}"}
    return {"name": f"PROOF:{label}", "ok": True, "detail": f"checked ({ptype})"}


def verify_mission(
    config_path: Path,
    regressions_path: Path | None,
    offline: bool = False,
    now_utc: datetime | None = None,
    base_dir: Path | None = None,
) -> dict:
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    now = now_utc or datetime.now(timezone.utc)
    checks = []
    warnings = []
    root = base_dir or config_path.parent.parent

    # 1. Dual Timezone Deadline & Phase Verification
    try:
        deadline = parse_utc(cfg["deadlineUtc"])
        code_freeze = parse_utc(cfg.get("codeFreezeUtc") or (deadline - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        edit_freeze = parse_utc(cfg.get("editFreezeUtc") or (deadline - timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        mins_left = int((deadline - now).total_seconds() // 60)
        if now >= deadline:
            phase = "CLOSED"
        elif now >= edit_freeze:
            phase = "EDIT_FREEZE"
        elif now >= code_freeze:
            phase = "CODE_FREEZE"
        else:
            phase = "BUILD"
        checks.append({
            "name": "DEADLINE_DUAL_TZ",
            "ok": code_freeze < edit_freeze <= deadline,
            "detail": (
                f"phase={phase} | sisa={mins_left}m | "
                f"deadline={fmt_dual(deadline)['wib']} ({fmt_dual(deadline)['utc']})"
            ),
        })
    except Exception as e:
        phase = "INVALID"
        checks.append({"name": "DEADLINE_DUAL_TZ", "ok": False, "detail": str(e)})

    # 2. Rollback Checkpoint Check
    rollback = str(cfg.get("rollbackCommit", "")).strip()
    checks.append({
        "name": "ROLLBACK_COMMIT_LOCKED",
        "ok": bool(rollback) and not rollback.startswith("TODO"),
        "detail": f"rollbackCommit={rollback or 'MISSING'}",
    })

    # 3. Live Public & Third-Party URL Checks
    urls = cfg.get("urls", [])
    if offline:
        warnings.append(f"[UNVERIFIED] Offline mode aktif: {len(urls)} URL publik dilewati.")
    else:
        for item in urls:
            checks.append(check_url(item))

    # 4. Cross-Surface Sync Checks (README, Mirror, Form, YouTube)
    required_tokens = cfg.get("sync", {}).get("requiredTokens", [])
    forbidden_tokens = cfg.get("sync", {}).get("forbiddenTokens", [])
    surfaces = cfg.get("sync", {}).get("surfaces", [])

    # Load automated regression patterns
    reg_rules = []
    if regressions_path and regressions_path.exists():
        reg_data = json.loads(regressions_path.read_text(encoding="utf-8"))
        reg_rules = reg_data.get("rules", [])
        checks.append({
            "name": "REGRESSION_GUARDS_LOADED",
            "ok": len(reg_rules) > 0,
            "detail": f"{len(reg_rules)} aturan regresi aktif dari {regressions_path.name}",
        })

    for surf in surfaces:
        spath = Path(surf["path"])
        if not spath.is_absolute():
            spath = root / spath
        sname = surf.get("name", surf["path"])
        optional = bool(surf.get("optional", False))
        if not spath.exists():
            if optional:
                warnings.append(f"[UNVERIFIED] Surface opsional tidak ditemukan: {surf['path']}")
            else:
                checks.append({
                    "name": f"SURFACE:{sname}",
                    "ok": False,
                    "detail": f"File tidak ditemukan: {spath}",
                })
            continue
        text = spath.read_text(encoding="utf-8", errors="ignore")
        missing = [t for t in required_tokens if t not in text]
        extra_req = [t for t in surf.get("requiredTokens", []) if t not in text]
        missing.extend(extra_req)
        found_bad = [t for t in forbidden_tokens if re.search(t, text, re.IGNORECASE)]
        for r in reg_rules:
            pat = r.get("forbidRegex")
            if pat and r.get("enabled", True):
                if re.search(pat, text, re.IGNORECASE):
                    found_bad.append(f"{r['id']}:{pat}")
        max_chars = surf.get("maxChars")
        char_fail = None
        if max_chars is not None and len(text) > int(max_chars):
            char_fail = f"len={len(text)} > max={max_chars}"
        ok = (not missing) and (not found_bad) and (char_fail is None)
        parts = [f"chars={len(text)}"]
        if missing:
            parts.append(f"MISSING={missing}")
        if found_bad:
            parts.append(f"FORBIDDEN={found_bad}")
        if char_fail:
            parts.append(char_fail)
        checks.append({"name": f"SURFACE:{sname}", "ok": ok, "detail": " | ".join(parts)})

    # 5. Proof Format Validation
    for proof in cfg.get("proofs", []):
        checks.append(check_proof_format(proof))

    # 6. Automated Test Command Execution (optional)
    test_cmd = cfg.get("testCommand")
    if test_cmd:
        if offline and cfg.get("skipTestInOffline"):
            warnings.append(f"[UNVERIFIED] testCommand dilewati di mode offline: {test_cmd}")
        else:
            try:
                proc = subprocess.run(
                    test_cmd,
                    shell=True,
                    cwd=str(root),
                    capture_output=True,
                    text=True,
                    timeout=180,
                )
                ok = proc.returncode == 0
                snippet = (proc.stdout or proc.stderr or "").strip().splitlines()
                last_line = snippet[-1] if snippet else f"exit={proc.returncode}"
                checks.append({
                    "name": "TEST_COMMAND",
                    "ok": ok,
                    "detail": f"exit={proc.returncode} | {last_line[:160]}",
                })
            except Exception as e:
                checks.append({"name": "TEST_COMMAND", "ok": False, "detail": f"ERROR: {e}"})

    passed = sum(1 for c in checks if c["ok"])
    failed = len(checks) - passed
    verdict = "GO" if failed == 0 else "NO-GO"

    payload = {
        "mission": cfg.get("missionName", config_path.stem),
        "config": str(config_path),
        "timestamp": fmt_dual(now),
        "timestamp_utc_iso": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "phase": phase,
        "git_head": get_git_head(),
        "offline": offline,
        "summary": {"total": len(checks), "passed": passed, "failed": failed},
        "verdict": verdict,
        "warnings": warnings,
        "checks": checks,
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:16]
    payload["receipt_sha256"] = digest
    return payload


def main():
    parser = argparse.ArgumentParser(description="Muse Sholeh v2.0 Master Verifier")
    parser.add_argument("--config", required=True, help="Path ke mission-config.json")
    parser.add_argument("--regressions", default="configs/regressions.json", help="Path ke regressions.json")
    parser.add_argument("--out", default="receipts/last-verify-receipt.json", help="Path output receipt JSON")
    parser.add_argument("--offline", action="store_true", help="Lewati cek jaringan HTTP (untuk CI/lokal)")
    parser.add_argument("--base-dir", default=None, help="Base directory untuk surface files")
    args = parser.parse_args()

    cfg_path = Path(args.config)
    reg_path = Path(args.regressions) if args.regressions else None
    base_dir = Path(args.base_dir) if args.base_dir else None

    result = verify_mission(cfg_path, reg_path, offline=args.offline, base_dir=base_dir)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print("=" * 68)
    print(f"MUSE SHOLEH v2.0 VERIFIER | {result['mission']}")
    print(f"Waktu   : {result['timestamp']['wib']} ({result['timestamp']['utc']})")
    print(f"Fase    : {result['phase']} | Git HEAD: {result['git_head']}")
    print(f"Receipt : {result['receipt_sha256']} -> {out_path}")
    print("-" * 68)
    for c in result["checks"]:
        mark = "PASS" if c["ok"] else "FAIL"
        print(f"[{mark}] {c['name']}: {c['detail']}")
    for w in result["warnings"]:
        print(f"[WARN] {w}")
    print("-" * 68)
    print(
        f"STATUS AKHIR: {result['verdict']} "
        f"({result['summary']['passed']}/{result['summary']['total']} lulus)"
    )
    print("=" * 68)
    sys.exit(0 if result["verdict"] == "GO" else 1)


if __name__ == "__main__":
    main()
