#!/usr/bin/env python3
"""
Muse Sholeh v2.0 — Permanent Anti-Repeat Regression Learner (Belajar 55% -> 100%)
Appends a lesson to BOTH core/PREFLIGHT_RULES.md AND configs/regressions.json in one atomic step.
"""
import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path


def add_regression(
    reg_id: str,
    category: str,
    title: str,
    symptom: str,
    rule: str,
    forbid_regex: str | None,
    rules_md: Path,
    reg_json: Path,
) -> dict:
    if forbid_regex:
        re.compile(forbid_regex)  # Validate regex syntax immediately

    data = json.loads(reg_json.read_text(encoding="utf-8")) if reg_json.exists() else {"version": "2.0", "rules": []}
    if any(r["id"] == reg_id for r in data["rules"]):
        raise ValueError(f"ID regresi sudah ada: {reg_id}")

    entry = {
        "id": reg_id,
        "category": category,
        "title": title,
        "symptom": symptom,
        "rule": rule,
        "forbidRegex": forbid_regex,
        "addedUtc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "enabled": True,
    }
    data["rules"].append(entry)
    reg_json.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    md_block = (
        f"\n### {reg_id} | {category} | {title}\n"
        f"- **Gejala:** {symptom}\n"
        f"- **Aturan Keras:** {rule}\n"
        + (f"- **Automated Regex Guard:** `{forbid_regex}`\n" if forbid_regex else "")
    )
    existing = rules_md.read_text(encoding="utf-8") if rules_md.exists() else "# PREFLIGHT RULES\n"
    rules_md.write_text(existing.rstrip() + "\n" + md_block, encoding="utf-8")
    return entry


def main():
    parser = argparse.ArgumentParser(description="Muse Sholeh v2.0 Permanent Regression Learner")
    parser.add_argument("--id", required=True, help="ID unik (mis. REG-013)")
    parser.add_argument("--category", required=True, help="Kategori (Otonomi/Penalaran/Verifikasi/Belajar/Kejujuran/Kecepatan Genting)")
    parser.add_argument("--title", required=True, help="Judul ringkas pelajaran")
    parser.add_argument("--symptom", required=True, help="Gejala kesalahan yang terjadi")
    parser.add_argument("--rule", required=True, help="Aturan keras pencegah terulang")
    parser.add_argument("--forbid", default=None, help="Regex terlarang opsional yang otomatis dicek verify_all.py")
    parser.add_argument("--rules-md", default="core/PREFLIGHT_RULES.md")
    parser.add_argument("--reg-json", default="configs/regressions.json")
    args = parser.parse_args()

    try:
        entry = add_regression(
            args.id,
            args.category,
            args.title,
            args.symptom,
            args.rule,
            args.forbid,
            Path(args.rules_md),
            Path(args.reg_json),
        )
        print(f"[LEARNED] {entry['id']} terkunci permanen di {args.rules_md} & {args.reg_json}")
    except Exception as e:
        print(f"[ERROR] Gagal mencatat regresi: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
