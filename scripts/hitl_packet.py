#!/usr/bin/env python3
"""
Muse Sholeh v2.0 — Human-Action Packet Builder (Otonomi & Kecepatan Genting)
Batches human-only actions (login, OTP, wallet sign) and runs preflight URL/staging checks FIRST.
Refuses to wake the human if any target link is down or OTP/FCFS payload is not 100% pre-staged.
"""
import argparse
import json
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

WIB = timezone(timedelta(hours=7))


def preflight_url(url: str, timeout: int = 10) -> tuple[bool, str]:
    if not url:
        return True, "No URL"
    req = urllib.request.Request(url, headers={"User-Agent": "MuseSholeh-HITL/2.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read(16384).decode("utf-8", errors="ignore")
            if resp.getcode() != 200:
                return False, f"HTTP {resp.getcode()}"
            if "DEPLOYMENT_PAUSED" in body or "503 Service Unavailable" in body:
                return False, "Service Down / DEPLOYMENT_PAUSED"
            return True, "HTTP 200 OK"
    except Exception as e:
        return False, f"ERROR: {e}"


def build_packet(data: dict, offline: bool = False) -> tuple[bool, str, list]:
    actions = data.get("actions", [])
    blockers = []
    ready_items = []
    for idx, act in enumerate(actions, 1):
        title = act.get("action", f"Aksi #{idx}")
        url = act.get("url", "")
        exp_min = act.get("expiryMinutes")
        pre_staged = bool(act.get("preStaged", False))

        if exp_min is not None and not pre_staged:
            blockers.append(
                f"{title}: Aksi berbatas waktu ({exp_min}m) tapi preStaged=false. "
                "Siapkan 100% input dulu baru panggil manusia!"
            )
            continue

        if url and not offline:
            ok, detail = preflight_url(url)
            if not ok:
                blockers.append(
                    f"{title}: Link {url} GAGAL preflight ({detail}). "
                    "Wajib AUTO-PIVOT ke Plan B sebelum membangunkan manusia!"
                )
                continue
        else:
            detail = "[UNVERIFIED - offline]" if url else "N/A"

        ready_items.append({**act, "preflight": detail})

    now_wib = datetime.now(WIB).strftime("%Y-%m-%d %H:%M WIB")
    lines = [
        f"# HUMAN-ACTION PACKET — {data.get('mission', 'Muse Sholeh')}",
        f"Dibuat: {now_wib} | Total aksi siap tap: {len(ready_items)}",
        "",
    ]
    for i, item in enumerate(ready_items, 1):
        lines.extend([
            f"## {i}. {item['action']}",
            f"- **Alasan wajib manusia:** {item.get('reason', '-')}",
            f"- **Link langsung:** {item.get('url', '-')}",
            f"- **Preflight Sholeh:** `{item['preflight']}`",
            f"- **Masa berlaku:** {item.get('expiryMinutes', 'Tidak ada')} menit (Pre-staged: `{item.get('preStaged', True)}`)",
            f"- **Lanjut otomatis setelah tap:** {item.get('autoNext', '-')}",
            "",
        ])
        # REG-015 anti-friksi: teks siap salin wajib tercetak langsung.
        if item.get("copyText"):
            lines.extend(["Teks siap salin (wajib ikut tercetak di chat):", "```", item["copyText"], "```", ""])
    return (len(blockers) == 0 and len(ready_items) > 0), "\n".join(lines), blockers


def main():
    parser = argparse.ArgumentParser(description="Muse Sholeh v2.0 HITL Packet Builder")
    parser.add_argument("--input", required=True, help="File JSON daftar aksi manusia")
    parser.add_argument("--out", default="receipts/human-action-packet.md", help="Output Markdown packet")
    parser.add_argument("--offline", action="store_true", help="Lewati HTTP preflight untuk tes lokal")
    args = parser.parse_args()

    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    ok, md, blockers = build_packet(data, offline=args.offline)

    if not ok:
        print("STATUS HITL: BLOCKED (DILARANG MEMBANGUNKAN MANUSIA)")
        for b in blockers:
            print(f"  - [BLOCK] {b}")
        sys.exit(1)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md, encoding="utf-8")
    print(f"STATUS HITL: READY -> {out_path}")
    print(md)
    sys.exit(0)


if __name__ == "__main__":
    main()
