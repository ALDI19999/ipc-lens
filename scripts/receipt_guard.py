#!/usr/bin/env python3
"""
Muse Sholeh v2.0 — Honesty Enforcer: "No Receipt, No Claim" (Kejujuran 70% -> 100%)
Scans draft status reports for readiness/completion claims that lack concrete verifiable proof
or explicit [UNVERIFIED] tags.
"""
import argparse
import re
import sys
from pathlib import Path

CLAIM_RE = re.compile(
    r"\b(siap|ready|live|verified|terverifikasi|beres|lolos|hijau|submitted|status:\s*go|100%\s*(sinkron|siap|aman|lolos))\b",
    re.IGNORECASE,
)

PROOF_PATTERNS = [
    re.compile(r"HTTP\s*[23]\d\d", re.IGNORECASE),
    re.compile(r"\b[0-9a-f]{7,40}\b"),  # commit hash / receipt sha256
    re.compile(r"\b\d+\s*/\s*\d+\b"),  # e.g. 85/85 tests
    re.compile(r"slot\s*\d{6,}", re.IGNORECASE),
    re.compile(r"[1-9A-HJ-NP-Za-km-z]{80,96}"),  # Solana tx sig
    re.compile(r"0x[0-9a-fA-F]{64}"),  # EVM tx hash
    re.compile(r"receipt_sha256", re.IGNORECASE),
    re.compile(r"exit\s*=\s*0", re.IGNORECASE),
    re.compile(r"\[UNVERIFIED\]"),
]


def has_proof(line: str) -> bool:
    return any(p.search(line) for p in PROOF_PATTERNS)


def audit_report(text: str) -> dict:
    violations = []
    lines = text.splitlines()
    for idx, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("```"):
            continue
        # Check line + immediate context (+/- 1 line) for evidence
        context = " ".join(lines[max(0, idx - 2) : min(len(lines), idx + 1)])
        m = CLAIM_RE.search(stripped)
        if m and not has_proof(context):
            violations.append({
                "line": idx,
                "matchedClaim": m.group(0),
                "text": stripped[:140],
                "fix": "Lampirkan bukti nyata (HTTP 200 / commit hash / rasio tes / receipt_sha256) atau beri label [UNVERIFIED]",
            })
    return {
        "ok": len(violations) == 0,
        "violationCount": len(violations),
        "violations": violations,
    }


def main():
    parser = argparse.ArgumentParser(description="Muse Sholeh v2.0 No-Receipt-No-Claim Auditor")
    parser.add_argument("--file", help="Path file draf laporan")
    parser.add_argument("--text", help="Teks laporan langsung")
    args = parser.parse_args()

    if args.file:
        text = Path(args.file).read_text(encoding="utf-8")
    elif args.text:
        text = args.text
    else:
        text = sys.stdin.read()

    res = audit_report(text)
    if res["ok"]:
        print("RECEIPT GUARD: PASS (Nol klaim tanpa bukti)")
        sys.exit(0)

    print(f"RECEIPT GUARD: BLOCKED ({res['violationCount']} klaim tanpa bukti/receipt)")
    for v in res["violations"]:
        print(f"  Baris {v['line']} ['{v['matchedClaim']}']: {v['text']}")
        print(f"    -> Fix: {v['fix']}")
    sys.exit(1)


if __name__ == "__main__":
    main()
